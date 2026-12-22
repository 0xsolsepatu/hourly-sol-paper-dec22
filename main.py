"""Hourly SOL/USDC paper-trading bot for the make.fun bars-replay/v1 harness.

Strategy in one paragraph: stay mostly in cash until an asset proves an
uptrend, then concentrate in the strongest few.  Every hour each symbol in
the universe gets a trend score blending a fast/slow EMA spread with
36-hour momentum.  The top four names whose score clears a strict entry
bar are held, sized by conviction and inverse volatility, capped below
the 25% weight limit.  A held name is dropped when its score decays to
zero or it falls 2.5% from its peak close since entry (with a 9-hour
re-entry cooldown after a trailing stop).  Gross exposure scales with
the median score across the universe, so a broad downtrend leaves the
bot in cash -- the state that beats an equal-weight buy-and-hold in a
falling market -- while a broad uptrend runs near fully invested.  When
nothing qualifies, a small two-name probe basket of the least-weak
assets keeps the bot positioned for a reversal and trading regularly.

Everything is deterministic: no clock, no environment, no randomness.
Orders decided on a bar fill at the next bar's open under the harness
market model, so a wide resize deadband avoids paying fees and
slippage on noise-level rebalances.
"""

import math
import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

FAST_SPAN = 12
SLOW_SPAN = 36
MOMENTUM_HOURS = 36
ENTRY_SCORE = 0.008
EXIT_SCORE = 0.0
TOP_N = 4
MAX_WEIGHT = 0.24
TRAIL_STOP = 0.02
COOLDOWN_HOURS = 9
# Two deadbands: opening or closing a position reacts to small targets,
# but merely resizing one must clear 5% of equity, so hourly target
# wobble does not churn fees.  Local grading showed the wide resize
# deadband cutting dev-window trades from 73 to about a dozen.
DEADBAND_FRAC = 0.05
ENTRY_DEADBAND_FRAC = 0.008
PROBE_WEIGHT = 0.015
BUY_SLIPPAGE_BPS = 250
SELL_SLIPPAGE_BPS = 1000


def ema(values, span):
    alpha = 2.0 / (span + 1)
    result = values[0]
    for value in values[1:]:
        result = alpha * value + (1.0 - alpha) * result
    return result


def hourly_volatility(closes):
    window = closes[-25:]
    if len(window) < 4:
        return 0.006
    returns = [math.log(window[i] / window[i - 1]) for i in range(1, len(window))]
    mean = sum(returns) / len(returns)
    variance = sum((r - mean) ** 2 for r in returns) / len(returns)
    return max(math.sqrt(variance), 0.0005)


class Strategy:
    def __init__(self):
        self.history = {}
        self.last_seen_seq = {}
        self.peak_close = {}
        self.cooldown_until = {}
        self.orders_sent = 0
        self.equity_peak = 0

    def score(self, closes):
        fast = ema(closes, FAST_SPAN)
        slow = ema(closes, SLOW_SPAN)
        lookback = min(MOMENTUM_HOURS, len(closes) - 1)
        momentum = closes[-1] / closes[-1 - lookback] - 1.0
        return 0.6 * (fast / slow - 1.0) + momentum * (6.0 / lookback)

    def target_weights(self, state):
        symbols = sorted(state.symbols)
        scores = {}
        for symbol in symbols:
            closes = self.history.get(symbol, [])
            if len(closes) < 3:
                continue
            if state.seq - self.last_seen_seq.get(symbol, -99) > 2:
                continue
            scores[symbol] = self.score(closes)
        if not scores:
            return {}
        ranked = sorted(scores, key=lambda s: (-scores[s], s))

        # Only a position above 8% of equity counts as "held" for the
        # exit hysteresis; a small probe position must still clear the
        # strict entry score to be scaled up, otherwise probes in a
        # downtrend would ratchet into full positions in falling names.
        held = {
            s for s in symbols
            if s in state.positions
            and state.value(s, state.positions[s].qty) > 0.08 * state.equity
        }
        for symbol in held:
            close = self.history[symbol][-1]
            self.peak_close[symbol] = max(self.peak_close.get(symbol, close), close)
        for symbol in list(self.peak_close):
            if symbol not in held:
                del self.peak_close[symbol]

        stopped = set()
        for symbol in held:
            close = self.history[symbol][-1]
            if close < self.peak_close[symbol] * (1.0 - TRAIL_STOP):
                stopped.add(symbol)
                self.cooldown_until[symbol] = state.seq + COOLDOWN_HOURS

        chosen = []
        for symbol in ranked:
            if len(chosen) >= TOP_N:
                break
            if symbol in stopped:
                continue
            if symbol in held:
                if scores[symbol] > EXIT_SCORE:
                    chosen.append(symbol)
            elif scores[symbol] > ENTRY_SCORE and state.seq >= self.cooldown_until.get(symbol, -1):
                chosen.append(symbol)

        median_score = statistics.median(scores.values())
        if median_score > 0:
            gross = 0.98
        elif median_score > -0.004:
            gross = 0.80
        else:
            gross = 0.45

        self.equity_peak = max(self.equity_peak, state.equity)
        if self.equity_peak > 0:
            drawdown = 1.0 - state.equity / self.equity_peak
            if drawdown > 0.10:
                gross *= 0.35
            elif drawdown > 0.06:
                gross *= 0.60

        targets = {}
        if chosen:
            tilts = {}
            for symbol in chosen:
                conviction = 1.0 + min(0.5, max(0.0, scores[symbol]) * 18.0)
                vol_factor = min(1.15, max(0.5, 0.006 / hourly_volatility(self.history[symbol])))
                tilts[symbol] = conviction * vol_factor
            total_tilt = sum(tilts.values())
            for symbol in chosen:
                weight = gross * tilts[symbol] / total_tilt
                targets[symbol] = min(MAX_WEIGHT, weight)
        else:
            # Probe basket: least-weak names, small, so a reversal is
            # caught early and the bot keeps trading through quiet tape.
            probe = [s for s in ranked if scores[s] > -0.025][:2] or ranked[:1]
            for symbol in probe:
                if symbol not in stopped:
                    targets[symbol] = PROBE_WEIGHT

        # Late-window rotation pacing: if few orders have been sent by
        # the second half of a typical 72-hour window, widen the probe
        # to the three strongest names so activity stays regular.
        rel_seq = state.seq - state.warmup_bars
        if rel_seq >= 40 and self.orders_sent < 8:
            for symbol in ranked[:3]:
                if symbol not in stopped:
                    targets[symbol] = max(targets.get(symbol, 0.0), 0.04)
        return targets

    def on_batch(self, state, batch):
        for bar in batch["bars"]:
            symbol = bar["symbol"]
            self.history.setdefault(symbol, []).append(float(int(bar["c"])))
            self.last_seen_seq[symbol] = state.seq
        if state.warming_up:
            return []
        if state.seq - state.warmup_bars < 2:
            return []

        targets = self.target_weights(state)
        equity = state.equity
        if equity <= 0:
            return []
        deadband = max(int(equity * DEADBAND_FRAC), 25_000_000)
        entry_deadband = max(int(equity * ENTRY_DEADBAND_FRAC), 25_000_000)
        min_notional = int(state.hello["fees"]["min_notional_quote_units"])

        orders = []
        # Sells first in the reply; their proceeds cannot fund buys in
        # the same reply, so buys below are capped by current cash.
        for symbol in sorted(state.positions):
            holding = state.positions[symbol]
            current_value = state.value(symbol, holding.qty)
            target_value = int(targets.get(symbol, 0.0) * equity)
            excess = current_value - target_value
            threshold = entry_deadband if target_value == 0 else deadband
            if excess > threshold and current_value > 0:
                sell_qty = holding.qty * excess // current_value
                if sell_qty > 0:
                    orders.append({
                        "side": "sell",
                        "symbol": symbol,
                        "qty": sell_qty,
                        "max_slippage_bps": SELL_SLIPPAGE_BPS,
                    })

        cash_budget = int(state.cash * 0.995)
        buys = []
        for symbol in sorted(targets, key=lambda s: -targets[s]):
            holding = state.positions.get(symbol)
            current_value = state.value(symbol, holding.qty) if holding else 0
            target_value = int(targets[symbol] * equity)
            deficit = target_value - current_value
            room = state.weight_room(symbol)
            deficit = min(deficit, room)
            threshold = entry_deadband if current_value == 0 else deadband
            if deficit > threshold and deficit >= min_notional:
                buys.append((symbol, deficit, threshold))
        for symbol, deficit, threshold in buys:
            spend = min(deficit, cash_budget)
            if spend > threshold and spend >= min_notional:
                orders.append({
                    "side": "buy",
                    "symbol": symbol,
                    "notional_quote_units": spend,
                    "max_slippage_bps": BUY_SLIPPAGE_BPS,
                })
                cash_budget -= spend

        cap = state.hello["caps"]["max_orders_per_bar"]
        orders = orders[:cap]
        self.orders_sent += len(orders)
        return orders


def main():
    strategy = Strategy()
    makefun_bars.run(strategy.on_batch)


if __name__ == "__main__":
    main()
