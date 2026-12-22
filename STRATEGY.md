# Strategy notes

## Competition shape

- Harness `bars-replay/v1`, hourly bars, 7 symbols (FARTCOIN, JITOSOL,
  POPCAT, RAY, SOL, WETH, WIF), $10,000 paper USDC, long only.
- Caps: 25% max weight per symbol, 10 open positions, 16 orders/bar.
- Costs: 10 bps fee + 5 bps modelled slippage per side, plus pool
  price impact (negligible at this size: pool depths are millions of
  USDC against a $2,500 max position).
- Guardrails: at least 8 trades, max drawdown at most 25%. Prizes
  require beating the equal-weight buy-and-hold baseline on the final
  72-hour forward window, which does not exist yet when entries close.

## Design choices

The final window is three days of unknown regime, so the bot is built
around regime asymmetry rather than dev-window fitting:

1. **Cash by default.** A strict entry score (EMA 12/36 spread plus
   36h momentum) must clear before real size is committed. In the dev
   window every symbol fell 3–14%; buy-and-hold lost 8.69% while a
   mostly-cash bot loses only on its probes and false starts.
2. **Concentration when proven.** Top four qualifying names, sized by
   conviction and inverse volatility, capped at 24% each, so a broad
   uptrend runs near fully invested and can outrun the equal-weight
   baseline instead of merely tracking it.
3. **Fast exits, slow re-entries.** Score decay to zero or a 2%
   trailing stop closes a position; a trailing stop also blocks
   re-entry for 9 hours, which local grading showed matters more
   than the exact entry threshold.
4. **Probe basket.** Two least-weak names at 1.5% each when nothing
   qualifies: cheap reversal optionality and regular trading for the
   minimum-trades guardrail. Probes must still clear the entry score
   to scale up — without that rule, probes ratcheted into falling
   names and cost about 1.2pp on the dev window.
5. **Wide resize deadband.** Resizing must clear 5% of equity;
   opening/closing react at 0.8%. This cut dev-window churn roughly
   fivefold in early variants.
6. **Drawdown brake.** Gross exposure is cut at 6% and 10% drawdown
   from the equity peak, keeping the 25% guardrail far away.

Parameters were sanity-checked against 72-hour sub-windows of the dev
data and synthetic trend/chop/reversal regimes, preferring settings
that were robust across regimes over the single best dev score.

## Local grading (kit dev window, 136 hourly bars)

Graded with the kit CLI (`grade-local --driver process`; this machine
has no Docker or Python 3.13, so the bot ran on Python 3.12 — the code
uses only long-stable standard-library features):

| Entry | Return | Net PnL | Trades | Max DD |
|---|---|---|---|---|
| This bot | -1.53% | -$152.82 | 53 | 1.62% |
| Buy-and-hold baseline | -8.69% | -$869.34 | 7 | 10.92% |

Guardrails compliant (trades and drawdown), and the harness's two
executions reproduced byte-identical action logs (`l1.reproduced`).
The dev window is a downtrend, so this mainly proves the defensive
side; the offensive side is exercised only if the final window rises.
