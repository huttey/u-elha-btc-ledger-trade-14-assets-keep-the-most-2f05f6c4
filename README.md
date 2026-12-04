# BTC Ledger: Trade 14 Assets, Keep the Most BTC

[![make.fun](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/huttey/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/huttey/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A capital-preservation trend bot for the make.fun BTC Ledger bounty
(harness `btc-ledger/v1`). It trades ETH, SOL and RAY against BTC on
15-minute candles, answering each candle line with one JSON decision.

Score is `final BTC × (1 − worst drawdown)`, so the bot trades rarely,
at minimum size, only on volatility-scaled trend strength, and exits
on a trailing stop or trend break. A guaranteed late trade ensures it
always ranks as a trader. See `STRATEGY.md` for the full design and
backtest results.

Run: `python3 -P -s main.py` (Python 3, standard library only,
deterministic, no network).

New to make.fun? Join here: https://make.fun/r/rsq9xkyh
