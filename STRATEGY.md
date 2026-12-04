# Strategy

## Metric first

Score = `F × (1 − D)` where F is final BTC and D the worst equity
drawdown. Drawdown is punished multiplicatively, each trade pays
0.3% per side, and only longs exist (assets vs BTC). So the bot is
built to lose slowly in bad regimes and participate modestly in
strong relative uptrends: few trades, minimum size, strict entry bar.

## How it decides

Per asset (ETH/SOL/RAY, BTC-quoted 15m closes) it tracks EMA8/EMA32,
16-step and 48-step momentum, and realised volatility (stdev of the
last 32 log returns). It also tracks its own cash, positions and
pending fills (fills land at the next candle's open; a missing next
candle rejects the order), so sizing and drawdown are computed on
real equity.

Entry (one position at a time, 20% of total holdings — the minimum):

- at least 48 steps of history, no entry after step 252;
- EMA8 above EMA32;
- 16-step momentum above `2.4 × vol × √16`, with a per-asset tilt
  (SOL ×1.15, RAY ×1.5) so higher-volatility assets must clear a
  higher bar — in practice this prefers ETH;
- 48-step momentum above `0.6 × vol × √48` (trend persistence, not a
  one-candle spike);
- close not extended more than `6 × vol` above EMA8 (no blowoff
  chasing), and the last candle not crashing;
- 24-step cooldown after an exit, at most 4 round trips, and no new
  entries once own equity drawdown exceeds 2.5%.

Exit (whole position; sell pct sized to cover it):

- trailing stop from the peak close since entry:
  `max(1.6%, 5 × vol)`;
- EMA trend break (EMA8 < EMA32 with negative 16-step momentum);
- stale position (128 steps with no momentum), and flat by step 282
  ahead of liquidation.

Guaranteed trade: if nothing has filled by step 200, buy 20% of the
strongest (vol-normalised momentum, ETH wins ties) asset on a
non-crashing candle, with a tight trailing stop and a 4-step maximum
hold. No filled trade means no prize, so this insurance is mandatory;
short holds tested better than long ones.

Deterministic: no network, clock, randomness, files or environment.
Garbage/empty lines answer `hold`; EOF exits cleanly.

## Testing

A local simulator (kept outside the repo) implements next-open fills,
0.3% fees, liquidation, equity series and drawdown scoring, and feeds
the bot BTC-quoted practice candles derived from the kit dataset
(asset USD ÷ BTC USD per step).

Practice window (1–4 Dec, ETH/BTC +9.5%, SOL/BTC +7.1%, RAY/BTC
+9.9%): **score 1.0015, final 1.0053 BTC, worst drawdown 0.38%,
4 filled trades** (guaranteed trade at step 200, then one ETH trend
trade). For reference, buy-20%-ETH-early-and-hold scored 1.0127 on
practice but carries full downside in a falling final window.

Synthetic regimes: correlated random walks (common factor + per-asset
volatility/beta) across up / down / chop / reversal / volatile /
calm-up scenarios, 40 seeds each, two independent seed sets.
Parameter variants were compared on median and lower-quartile score,
not practice alone:

- Looser momentum bars (1.2–1.6×) traded more and scored worse
  (median ≈0.991–0.993, q1 ≈0.982–0.985): fee drag and drawdown.
- Size 30/40 was strictly worse than 20 (median 0.989/0.985).
- A looser trend family captured more upside (up-regime median
  ≈1.006) but with worse lower quartile (≈0.989) and practice
  drawdown 0.84–1.44%.
- Guarantee-only (never trade otherwise) had the best median
  (≈0.997) but no upside if the final window trends up.
- Chosen parameters: synthetic median ≈0.997, q1 ≈0.994, median
  drawdown ≈0.35%, up-regime median ≈1.004–1.005, down/chop/volatile
  ≈0.995–0.997, zero no-trade runs in 480 simulations.

Determinism verified: two subprocess runs on the practice feed
produced byte-identical output (864 lines).
