# Strategy

## Metric first

Score = `F × (1 − D)` where F is final BTC and D the worst equity
drawdown, and only the top 3 entries are paid. So the objective is
the upper tail, not the median: a near-flat bot places only in a
down/chop final, while a trending final needs real capture. The bot
therefore keeps a strict entry bar (rare in chop/down, preserving
the near-flat finish there) but trades large size with a pyramid add
once a position proves itself, so trends are captured hard. Only
longs exist (assets vs BTC); each trade pays 0.3% per side.

## How it decides

Per asset (ETH/SOL/RAY, BTC-quoted 15m closes) it tracks EMA8/EMA32,
16-step and 48-step momentum, and realised volatility (stdev of the
last 32 log returns). It also tracks its own cash, positions and
pending fills (fills land at the next candle's open; a missing next
candle rejects the order), so sizing and drawdown are computed on
real equity.

Entry (one position at a time, 55% of total holdings):

- at least 24 steps of history, no entry after step 252;
- EMA8 above EMA32;
- 16-step momentum above `2.4 × vol × √16`, with a per-asset tilt
  (SOL ×1.15, RAY ×1.5) so higher-volatility assets must clear a
  higher bar — in practice this prefers ETH;
- 48-step momentum above `1.0 × vol × √48` when 48 steps of history
  exist (trend persistence, not a one-candle spike);
- close not extended more than `6 × vol` above EMA8 (no blowoff
  chasing), and the last candle not crashing;
- after a winning round trip (equity above 1.002) the momentum bar
  loosens to `1.6 × vol × √16`: the regime has proven it trends, so
  re-entries capture the continuation;
- 8-step cooldown after an exit, at most 4 round trips, and no new
  entries once own equity drawdown exceeds 2.5%.

Pyramid: once per position, add 25% of total holdings when the
position is more than 2% in profit, 16-step momentum is still
positive and EMA8 is above EMA32 (never on the guaranteed trade,
never after step 240). Entry/peak bookkeeping stays with the
original fill, so the trailing stop is not loosened by the add.

Exit (whole position; sell pct sized to cover it):

- trailing stop from the peak close since entry:
  `max(2.5%, 6 × vol)`;
- stale position (128 steps with no momentum), and flat by step 282
  ahead of liquidation. No EMA trend-break exit: it cut winners and
  hurt the tail in testing.

Guaranteed trade: if nothing has filled by step 200, buy 20% of the
strongest (vol-normalised momentum, ETH wins ties) asset on a
non-crashing candle, with a tight trailing stop and a 4-step maximum
hold. No filled trade means no prize, so this insurance is mandatory.

Deterministic: no network, clock, randomness, files or environment.
Garbage/empty lines answer `hold`; EOF exits cleanly.

## Testing

A local simulator (kept outside the repo) implements next-open fills,
0.3% fees, liquidation, equity series and drawdown scoring, and feeds
the bot BTC-quoted practice candles derived from the kit dataset
(asset USD ÷ BTC USD per step).

Practice window (1–4 Dec, ETH/BTC +9.5%, SOL/BTC +7.1%, RAY/BTC
+9.9%): **score 1.0065, final 1.0169 BTC, worst drawdown 1.02%,
4 filled trades** (guaranteed trade at step 200, then a 55% ETH entry
at step 242 held to step 282). The previous capital-preservation
version scored 1.0015 on practice; buy-20%-ETH-early-and-hold scored
1.0127 but carries full downside in a falling final window.

Synthetic regimes: correlated random walks (common factor + per-asset
volatility/beta, realistic magnitudes) across strong-up (+11%),
mild-up (+5%), chop, down (−6%), volatile reversal and V-recovery,
60 seeds per regime, two independent seed sets (720 runs pooled).
Variants were compared on upper-tail metrics — q90 score and
P(score > 1.02) — subject to q10 above 0.96 and down/chop
P(score > 0.998) not collapsing versus the previous version:

- Previous version (size 20, strict bar, tight trail): q90 1.009,
  P(>1.02) 0.019, median 0.997, q10 0.991, down/chop P(>0.998) 0.208.
- Loose bars (1.2–1.6×) at size 35–60: q90 up to ~1.048 and
  P(>1.02) up to 0.247, but chop median fell to ~0.97 and down/chop
  P(>0.998) collapsed to ~0.08 — any sizeable chop trade forfeits
  the near-flat finish. Rejected.
- Tiered sizing on signal strength: rarely triggered at useful
  thresholds, and triggered into the practice dip at loose ones.
  Rejected.
- Chosen (strict 2.4 bar, size 55, pyramid +25 at +2%, wide trail,
  loose re-entry after a win): **q90 1.048, q75 1.008, median 0.997,
  q10 0.966, P(>1.02) 0.204, P(>0.998) 0.415, median drawdown
  1.27%, down/chop P(>0.998) 0.225** (no collapse), regime medians
  strong-up 1.003 / mild-up 0.993 / chop 0.995 / down 0.996 /
  reversal 0.992 / V-recovery 1.031, zero no-trade runs in 720.

Determinism verified: two subprocess runs on the practice feed
produced byte-identical output (864 lines).
