"""Real local model fits, with synthetic data and no market/network dependencies."""
import os
import sys
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import api
import prediction_service as p


def bars(n=150):
    rng = np.random.RandomState(420)
    return p._standardize_ohlcv(pd.DataFrame({
        "Close": 100 + np.cumsum(rng.normal(0, 1.3, n)),
        "Volume": rng.uniform(50000, 200000, n),
    }, index=pd.bdate_range("2025-01-02", periods=n)))


class ForecastRegressionTests(unittest.TestCase):
    def setUp(self):
        p._CACHE.clear()
        self.addCleanup(p._CACHE.clear)

    def test_mm01_pinned_stack_runs_offline_forecast(self):
        # Exercise the lazy MLForecast/CatBoost import which a mocked route misses.
        with patch.object(p, "_load_canonical_ohlcv", return_value=bars()), \
                patch.object(api.yf, "Ticker") as ticker, \
                patch.object(api, "verify_clerk_token", return_value={"sub": "forecast-test"}):
            ticker.return_value.info = {"symbol": "TEST"}
            result = api.app.test_client().get("/predict/LinReg/TEST", headers={"Authorization": "Bearer test"})
        self.assertEqual(result.status_code, 200, result.get_json())
        self.assertEqual(len(result.get_json()["predictions"]), 7)
        self.assertIn("catboost", p._build_ml_models())

    def test_mm05_volume_only_affects_subsequent_sessions(self):
        data = bars()
        revised = data.copy()
        revised.iloc[-1, 4] *= 5
        frame = p._build_long_frame(revised, "TEST")
        pd.testing.assert_frame_equal(frame, p._build_long_frame(data, "TEST"))
        future = p._build_future_exogenous(frame, [data.index[-1] + pd.Timedelta(days=1)], revised)
        for window in [5, 20]:
            col = f"volume_ratio_{window}"
            self.assertAlmostEqual(frame[col].iloc[-1], data.Volume.iloc[-2] / data.Volume.iloc[-window-1:-1].mean())
            self.assertAlmostEqual(future[col].iloc[0], revised.Volume.iloc[-1] / revised.Volume.tail(window).mean())

    def test_mm06_later_close_cannot_change_earlier_ensemble(self):
        data = bars()
        with patch.object(p, "_load_canonical_ohlcv", return_value=data), \
                patch.object(p, "_build_ml_models", side_effect=lambda: {"linear_regression": p.LinearRegression()}), \
                patch.object(p, "_ensemble_weights_from_recent_cv", wraps=p._ensemble_weights_from_recent_cv) as weights:
            baseline = p.rolling_window_backtest("TEST", test_days=10)
            p._CACHE.clear()
            data.iloc[-1, 3] += 10
            revised = p.rolling_window_backtest("TEST", test_days=10)
        self.assertNotEqual(baseline["actuals"][-1], revised["actuals"][-1])
        self.assertEqual([len(c.args[0]) for c in weights.call_args_list], [140, 140])
        self.assertEqual(baseline["models"]["ensemble"]["predictions"], revised["models"]["ensemble"]["predictions"])

    def test_mm07_route_preserves_validation_weights(self):
        breakdown = {"linear_regression": np.full(7, 100.0), "random_forest": np.full(7, 200.0)}
        with patch.object(p, "_load_canonical_ohlcv", return_value=bars()), \
                patch.object(api.yf, "Ticker") as ticker, \
                patch.object(api, "verify_clerk_token", return_value={"sub": "forecast-test"}), \
                patch.object(p, "ensemble_predict") as predict:
            ticker.return_value.info = {"symbol": "TEST"}
            for first, expected in [(0.9, 110), (0.1, 190)]:
                weights = {"linear_regression": first, "random_forest": 1 - first}
                predict.return_value = p._compute_weighted_ensemble(breakdown, weights), breakdown
                res = api.app.test_client().get("/predict/ensemble/TEST", headers={"Authorization": "Bearer test"})
                self.assertEqual(res.status_code, 200, res.get_json())
                self.assertEqual(res.get_json()["recentPredicted"], expected)
                self.assertEqual(res.get_json()["ensembleMethod"], "weighted_average")

    def test_mm08_forecasts_are_compared_to_the_last_observed_close(self):
        actual = np.array([100., 101., 102.])
        below_market = np.array([90., 91., 92.])
        self.assertEqual(p._evaluation_metrics(actual, below_market)["directional_accuracy"], 0)
        self.assertEqual(p.calculate_trading_returns(below_market, actual)["num_trades"], 0)
        above_market = np.array([110., 109., 108.])
        self.assertEqual(p._evaluation_metrics(actual, above_market)["directional_accuracy"], 100)
        self.assertEqual(p.calculate_trading_returns(above_market, actual)["final_value"], 10200)
