#!/usr/bin/env python3
"""BTC Ledger bot: strict-entry, big-size trend trader vs BTC.

Score = final BTC * (1 - worst drawdown), and only the top 3 entries
are paid, so the objective is the upper tail, not the median: a
near-flat bot places only in a down/chop final. Design: a strict
volatility-scaled entry bar (rare in chop/down, so capital and the
near-flat finish survive there), but large size plus one pyramid add
once a position is in profit, so a trending final is captured hard.
Wide trailing-stop exits, an equity-drawdown halt, a looser re-entry
bar after a winning round trip, and a guaranteed late trade so the
entry always ranks as a trader.
Deterministic, stdlib only, no network / clock / files / env.
"""
import sys
import json
import math

ASSETS = ("ETH", "SOL", "RAY")
STEP_MS = 900000
FEE = 0.003

# Parameters chosen for the upper tail (top-3 payout) on practice +
# synthetic regimes, two seed sets (see STRATEGY.md). Looser bars
# (1.2-1.6) with size 35-60 raised the tail further but collapsed
# down/chop finishes (median chop ~0.97, P(score>0.998) ~0); keeping
# the strict 2.4 bar and raising size + adding a pyramid kept the
# down/chop near-flat finish while lifting q90 from ~1.009 to ~1.048.
PARAMS = dict(
    warmup=24,          # steps of history before normal entries
    size=55,            # % of total holdings per entry
    mom16_vol=2.4,      # mom16 must exceed this * vol*sqrt(16)
    loose_bar=1.6,      # mom16 bar after a winning round trip
    mom48_min=0.0,      # mom48 floor (fraction)
    mom48_vol=1.0,      # mom48 must also exceed this * vol*sqrt(48)
                        # (skipped while mom48 history is unavailable)
    bar_sol=1.15,       # per-asset entry-bar multipliers (vol already
    bar_ray=1.5,        # scales the bar; these tilt away from RAY/SOL)
    trend_exit=0,       # 1 = exit on EMA trend break, 0 = trailing only
    ext_max_vol=6.0,    # close may exceed EMA8 by at most this * vol
    trail_vol=6.0,      # trailing stop = max(trail_floor, trail_vol*vol)
    trail_floor=0.025,
    pyramid_size=25,    # % add once, when position is in profit
    pyramid_profit=0.02,
    cooldown=8,         # steps after an exit before re-entry
    max_round_trips=4,
    dd_halt=0.025,      # stop new entries beyond this equity drawdown
    last_entry_step=252,
    guarantee_step=200, # force a trade if none filled by here
    guarantee_hold=4,   # max steps to hold the guaranteed trade
)


def _ema(prev, x, n):
    if prev is None:
        return x
    k = 2.0 / (n + 1.0)
    return prev + k * (x - prev)


class Asset:
    __slots__ = ("closes", "ema_fast", "ema_slow", "last_t", "last_close")

    def __init__(self):
        self.closes = []
        self.ema_fast = None
        self.ema_slow = None
        self.last_t = None
        self.last_close = None

    def update(self, t, close):
        self.closes.append(close)
        if len(self.closes) > 160:
            self.closes = self.closes[-160:]
        self.ema_fast = _ema(self.ema_fast, close, 8)
        self.ema_slow = _ema(self.ema_slow, close, 32)
        self.last_t = t
        self.last_close = close

    def mom(self, n):
        if len(self.closes) <= n:
            return None
        return self.closes[-1] / self.closes[-1 - n] - 1.0

    def vol(self, n=32):
        c = self.closes[-(n + 1):]
        if len(c) < 9:
            return None
        rets = [math.log(c[i] / c[i - 1]) for i in range(1, len(c))]
        m = sum(rets) / len(rets)
        var = sum((r - m) ** 2 for r in rets) / len(rets)
        return math.sqrt(var)


class Bot:
    def __init__(self, params=None):
        self.p = dict(PARAMS)
        if params:
            self.p.update(params)
        self.assets = {a: Asset() for a in ASSETS}
        self.cash = 1.0
        self.qty = {a: 0.0 for a in ASSETS}
        self.pending = {}          # asset -> (kind, amount, decision_t)
        self.step = -1
        self.cur_t = None
        self.filled = 0
        self.round_trips = 0
        self.cooldown_until = -1
        self.peak_equity = 1.0
        self.equity = 1.0
        # open-position bookkeeping
        self.pos_asset = None
        self.entry_price = None
        self.entry_step = None
        self.peak_close = None
        self.guarantee_pos = False
        self.pyramided = False  # pyramid add already used this position

    # ---------- accounting ----------
    def equity_now(self):
        e = self.cash
        for a in ASSETS:
            if self.qty[a] > 0 and self.assets[a].last_close:
                e += self.qty[a] * self.assets[a].last_close
        return e

    def _process_pending(self, asset, t, open_px):
        pend = self.pending.pop(asset, None)
        if pend is None:
            return
        kind, amount, decision_t = pend
        if t != decision_t + STEP_MS or open_px <= 0:
            return  # missing next candle: order rejected, no fill
        if kind == "buy":
            spend = min(amount, self.cash)
            if spend <= 0:
                return
            self.cash -= spend
            self.qty[asset] += spend * (1.0 - FEE) / open_px
            self.filled += 1
            if self.pos_asset == asset:
                # pyramid fill: keep original entry/peak bookkeeping
                if self.peak_close is None or open_px > self.peak_close:
                    self.peak_close = open_px
            else:
                self.pos_asset = asset
                self.entry_price = open_px
                self.entry_step = self.step
                self.peak_close = open_px
                self.pyramided = False
        else:  # sell: amount is qty to sell
            q = min(amount, self.qty[asset])
            if q <= 0:
                return
            self.qty[asset] -= q
            self.cash += q * open_px * (1.0 - FEE)
            self.filled += 1
            if self.qty[asset] <= 1e-15:
                self.qty[asset] = 0.0
                if self.pos_asset == asset:
                    self.pos_asset = None
                    self.entry_price = None
                    self.guarantee_pos = False
                    self.round_trips += 1
                    self.cooldown_until = self.step + self.p["cooldown"]

    def _sell_pct(self, asset):
        """Percent of total holdings that covers the whole position."""
        e = self.equity_now()
        pos_val = self.qty[asset] * (self.assets[asset].last_close or 0.0)
        if e <= 0:
            return 100
        pct = int(math.ceil(pos_val / e * 100.0)) + 1
        return max(20, min(100, pct))

    def _place_sell(self, asset, t):
        e = self.equity_now()
        pct = self._sell_pct(asset)
        value = min(e * pct / 100.0,
                    self.qty[asset] * self.assets[asset].last_close)
        q = value / self.assets[asset].last_close
        self.pending[asset] = ("sell", q, t)
        return {"action": "sell", "pct": pct}

    def _place_buy(self, asset, t, size):
        e = self.equity_now()
        spend = e * size / 100.0
        pending_buys = sum(v[1] for v in self.pending.values()
                           if v[0] == "buy")
        if spend > self.cash - pending_buys:
            return {"action": "hold"}
        self.pending[asset] = ("buy", spend, t)
        return {"action": "buy", "pct": int(size)}

    # ---------- signals ----------
    def _entry_ok(self, asset):
        a = self.assets[asset]
        if len(a.closes) < self.p["warmup"]:
            return False, 0.0
        vol = a.vol()
        mom16 = a.mom(16)
        mom48 = a.mom(48)
        if vol is None or mom16 is None or vol <= 0:
            return False, 0.0
        if a.ema_fast is None or a.ema_fast <= a.ema_slow:
            return False, 0.0
        # vol-scaled momentum bar: RAY (high vol) must clear more.
        # After a winning round trip the bar loosens: the regime has
        # proven it trends, so re-entries capture the continuation.
        tilt = {"ETH": 1.0, "SOL": self.p["bar_sol"],
                "RAY": self.p["bar_ray"]}[asset]
        bar = self.p["mom16_vol"]
        if self.round_trips >= 1 and self.equity > 1.002:
            bar = self.p["loose_bar"]
        if mom16 < bar * tilt * vol * 4.0:
            return False, 0.0
        if mom48 is not None and mom48 < self.p["mom48_min"]:
            return False, 0.0
        if self.p["mom48_vol"] > 0 and mom48 is not None:
            if mom48 < self.p["mom48_vol"] * vol * 6.93:
                return False, 0.0
        # do not chase a blowoff far above the fast EMA
        ext = a.last_close / a.ema_fast - 1.0
        if ext > self.p["ext_max_vol"] * vol:
            return False, 0.0
        # last candle not crashing
        if len(a.closes) >= 2 and a.closes[-1] / a.closes[-2] - 1.0 < -3.0 * vol:
            return False, 0.0
        score = mom16 / (vol * 4.0)  # vol-normalised strength
        return True, score

    def _exit_signal(self, asset):
        a = self.assets[asset]
        vol = a.vol() or 0.003
        close = a.last_close
        if self.peak_close is None or close > self.peak_close:
            self.peak_close = close
        trail = max(self.p["trail_floor"], self.p["trail_vol"] * vol)
        if self.guarantee_pos:
            trail = min(trail, 0.009)
        if close < self.peak_close * (1.0 - trail):
            return True
        mom16 = a.mom(16)
        if (self.p["trend_exit"] and a.ema_fast is not None
                and a.ema_slow is not None
                and a.ema_fast < a.ema_slow
                and mom16 is not None and mom16 < 0):
            return True
        held = self.step - (self.entry_step or self.step)
        if self.guarantee_pos and (held >= self.p["guarantee_hold"]
                                   or self.step >= 270):
            return True
        if held >= 128 and (mom16 is None or mom16 <= 0):
            return True
        if self.step >= 282:  # be flat into liquidation
            return True
        return False

    def _best_guarantee_asset(self):
        best, best_score = None, None
        for name in ASSETS:  # ETH first: wins ties, lowest vol
            a = self.assets[name]
            mom16 = a.mom(16)
            if mom16 is None:
                continue
            vol = a.vol() or 0.003
            score = mom16 / max(vol, 1e-9)
            if best_score is None or score > best_score:
                best, best_score = name, score
        return best

    # ---------- main decision ----------
    def decide(self, asset, t, open_px, close_px):
        if asset not in self.assets or close_px <= 0 or open_px <= 0:
            return {"action": "hold"}
        if t != self.cur_t:
            self.cur_t = t
            self.step += 1
        self._process_pending(asset, t, open_px)
        self.assets[asset].update(t, close_px)
        self.equity = self.equity_now()
        if self.equity > self.peak_equity:
            self.peak_equity = self.equity
        dd = 1.0 - self.equity / self.peak_equity if self.peak_equity else 0.0

        # exits first, on the held asset's own line
        if self.pos_asset == asset and asset not in self.pending:
            if self._exit_signal(asset):
                return self._place_sell(asset, t)
            # pyramid once: add size only to a proven winner whose
            # trend is still intact, never to the guaranteed trade
            a = self.assets[asset]
            mom16 = a.mom(16)
            if (not self.pyramided and not self.guarantee_pos
                    and self.entry_price
                    and close_px > self.entry_price
                    * (1.0 + self.p["pyramid_profit"])
                    and self.step < 240
                    and mom16 is not None and mom16 > 0
                    and a.ema_fast is not None and a.ema_slow is not None
                    and a.ema_fast > a.ema_slow):
                act = self._place_buy(asset, t, self.p["pyramid_size"])
                if act.get("action") == "buy":
                    self.pyramided = True
                return act
            return {"action": "hold"}
        if self.pos_asset is not None or self.pending:
            return {"action": "hold"}

        # guaranteed trade: no fill yet and time is running out
        if self.filled == 0 and self.step >= self.p["guarantee_step"]:
            best = self._best_guarantee_asset()
            a = self.assets[asset]
            crashing = (len(a.closes) >= 2
                        and a.closes[-1] / a.closes[-2] - 1.0 < -0.015)
            if asset == best and (not crashing or self.step >= 240):
                if self.step <= 276:
                    self.guarantee_pos = True
                    return self._place_buy(asset, t, 20)
            return {"action": "hold"}

        # normal entries
        if self.step > self.p["last_entry_step"]:
            return {"action": "hold"}
        if self.step < self.cooldown_until:
            return {"action": "hold"}
        if self.round_trips >= self.p["max_round_trips"]:
            return {"action": "hold"}
        if dd > self.p["dd_halt"]:
            return {"action": "hold"}
        ok, _score = self._entry_ok(asset)
        if ok:
            return self._place_buy(asset, t, self.p["size"])
        return {"action": "hold"}


def main():
    bot = Bot()
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        action = {"action": "hold"}
        if line:
            try:
                msg = json.loads(line)
                asset = msg["asset"]
                t = int(msg["t"])
                open_px = int(msg["open"]) / 1e12
                close_px = int(msg["close"]) / 1e12
                action = bot.decide(asset, t, open_px, close_px)
            except Exception:
                action = {"action": "hold"}
        out.write(json.dumps(action) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
