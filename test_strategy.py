"""Unit tests for the strategy's scoring and target-weight logic."""

import unittest

from main import Strategy, ema, hourly_volatility


class FakeHolding:
    def __init__(self, qty):
        self.qty = qty


class FakeState:
    """Minimal stand-in for the shim's BarsState."""

    def __init__(self, symbols, positions=None, equity=10_000_000_000):
        self.symbols = {s: {"symbol": s} for s in symbols}
        self.positions = positions or {}
        self.equity = equity
        self.cash = equity
        self.seq = 40
        self.warmup_bars = 0
        self.warming_up = False
        self.hello = {
            "fees": {"min_notional_quote_units": "1000000"},
            "caps": {"max_orders_per_bar": 16, "max_weight_bps": 2500},
        }

    def value(self, symbol, qty, price=None):
        return qty

    def weight_room(self, symbol):
        return self.equity // 4


def rising(start=100.0, step=0.004, bars=48):
    return [start * (1.0 + step) ** i for i in range(bars)]


def falling(start=100.0, step=0.004, bars=48):
    return [start * (1.0 - step) ** i for i in range(bars)]


class TestHelpers(unittest.TestCase):
    def test_ema_of_constant_series(self):
        self.assertAlmostEqual(ema([5.0] * 20, 12), 5.0)

    def test_ema_tracks_rising_series_below_last(self):
        series = rising()
        self.assertLess(ema(series, 12), series[-1])
        self.assertGreater(ema(series, 12), ema(series, 36))

    def test_volatility_positive(self):
        self.assertGreater(hourly_volatility(rising(step=0.01)), 0.0)


class TestScoring(unittest.TestCase):
    def test_uptrend_scores_positive_downtrend_negative(self):
        strategy = Strategy()
        self.assertGreater(strategy.score(rising()), 0.008)
        self.assertLess(strategy.score(falling()), 0.0)


class TestTargets(unittest.TestCase):
    def make_strategy(self, histories):
        strategy = Strategy()
        strategy.orders_sent = 20
        strategy.history = histories
        strategy.last_seen_seq = {s: 40 for s in histories}
        return strategy

    def test_uptrend_universe_gets_concentrated_targets(self):
        histories = {s: rising(step=0.003 + 0.001 * i)
                     for i, s in enumerate(["AAA", "BBB", "CCC", "DDD", "EEE"])}
        strategy = self.make_strategy(histories)
        targets = strategy.target_weights(FakeState(list(histories)))
        self.assertEqual(len(targets), 4)
        self.assertTrue(all(0.0 < w <= 0.24 for w in targets.values()))
        self.assertGreater(sum(targets.values()), 0.7)

    def test_downtrend_universe_falls_back_to_small_probe(self):
        histories = {s: falling() for s in ["AAA", "BBB", "CCC", "DDD"]}
        strategy = self.make_strategy(histories)
        targets = strategy.target_weights(FakeState(list(histories)))
        self.assertLessEqual(len(targets), 2)
        self.assertTrue(all(w <= 0.05 for w in targets.values()))

    def test_deterministic_targets(self):
        histories = {s: rising(step=0.002 + 0.001 * i)
                     for i, s in enumerate(["AAA", "BBB", "CCC", "DDD"])}
        first = self.make_strategy(dict(histories)).target_weights(FakeState(list(histories)))
        second = self.make_strategy(dict(histories)).target_weights(FakeState(list(histories)))
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
