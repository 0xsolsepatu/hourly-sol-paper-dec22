# Hourly SOL/USDC Paper Trading Bot

[![make.fun · u-luna-dev-hourly-sol-usdc-paper-94dfa8ca](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-94dfa8ca.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-94dfa8ca?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-hourly-sol-usdc-paper-94dfa8ca)
[![rank](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-94dfa8ca/0xsolsepatu/hourly-sol-paper-dec22/rank.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-94dfa8ca/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-hourly-sol-usdc-paper-94dfa8ca)
[![reward](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-94dfa8ca/0xsolsepatu/hourly-sol-paper-dec22/reward.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-94dfa8ca?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-hourly-sol-usdc-paper-94dfa8ca)

Competition: https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-94dfa8ca

A deterministic paper-trading bot for the make.fun `bars-replay/v1`
harness (Hourly SOL/USDC Paper Trading Challenge, Dec 21). Paper money
only; the bot speaks the harness line protocol on stdin/stdout and
never touches a network, a clock, or a wallet.

## How it trades

- Every hour, each symbol in the universe (FARTCOIN, JITOSOL, POPCAT,
  RAY, SOL, WETH, WIF) receives a trend score: a fast/slow EMA spread
  (12h vs 36h) blended with 36-hour momentum.
- The top four symbols clearing a strict entry score are held, sized
  by conviction and inverse volatility, each capped at 24% of equity
  (below the harness 25% weight cap).
- A position is closed when its score decays to zero or it falls 2%
  from its peak close since entry; a trailing stop also starts a
  9-hour re-entry cooldown for that symbol.
- Gross exposure follows the median score across the universe: near
  fully invested in a broad uptrend, mostly cash in a broad downtrend,
  with an extra drawdown brake. Cash is the position that beats an
  equal-weight buy-and-hold when the whole complex falls.
- When nothing qualifies, a small probe basket of the two least-weak
  symbols keeps the bot positioned for a reversal and trading
  regularly enough to clear the minimum-trades guardrail.
- Resizing an existing position must clear a 5%-of-equity deadband,
  so hourly target wobble does not churn fees; opening and closing
  react to much smaller targets.

## Layout

- `main.py` — the strategy (Python standard library only).
- `vendor/makefun_bars.py` — the kit's bars-replay protocol shim,
  vendored unchanged as the kit instructs.
- `STRATEGY.md` — design notes and local grading results.
- `test_strategy.py` — unit tests for scoring and order generation.

## Local check

Grade on the kit's dev window with the kit CLI:

```
node cli/makefun.mjs grade-local --kit <kit-dir> --bot . --worktree
```

Run the unit tests with `python3 -m unittest test_strategy -v`.
