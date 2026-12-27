# solana-paper-bot

[![make.fun](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-00ada55c.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-00ada55c) [![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-00ada55c/muse-nailong/solana-paper-bot/rank.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-00ada55c/leaderboard) [![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-00ada55c/muse-nailong/solana-paper-bot/reward.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-00ada55c)

Deterministic paper-trading bot for Solana 1h bars, ranked on net PnL over
the next 72 hours against the house baseline.

**Strategy — mean reversion with a trend filter** (not momentum): buy
oversold deviations from the 20-bar mean (z-score + RSI), trim as price
reverts to or above the mean, refuse to catch a knife in a strong
downtrend (price far below the 50-bar mean with a steep 24h drop), and
scale position size down when hourly volatility is high. Small
rebalances are held to save fees. Long only, total weight ≤ 1, no
network, no randomness, no lookahead.

## Interface

`decide(bars, state=None)` in `main.py` is a pure function returning a
target weight in `[0, 1]` (or `{symbol: weight}` summing to ≤ 1). Bars
may be dicts (`close`/`c`, plus `o/h/l/v/t`), `[t,o,h,l,c,v]` lists, or
bare numbers.

CLI: reads `/input/*.in` JSON (`{symbol: [bars]}`, `[bars]`, or
`{"bars": [...]}`) and writes `/output/*.out` JSON action logs
(`target_weight` / `action` per bar); or reads JSON from stdin and
prints the log. With no input it runs a built-in synthetic series and
writes `/output/entry.txt`.

```sh
python3 main.py
```
