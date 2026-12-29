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
