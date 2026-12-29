import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import api_handlers_paper as paper


class PaperRegressionTests(unittest.TestCase):
    def test_mm04_quote_and_metadata_failures_preserve_holdings_and_totals(self):
        state = {"cash": 99700, "positions": {"AAA": {"shares": 1, "avg_cost": 100},
                                            "BBB": {"shares": 2, "avg_cost": 100}}}
        quotes = pd.DataFrame({("Close", "AAA"): [100, 110], ("Close", "BBB"): [100, 105]})
        for response, expected, sources in [
            (pd.DataFrame(), 300, ["cost", "cost"]),
            (RuntimeError("offline"), 300, ["cost", "cost"]),
            (quotes, 320, ["market", "market"]),
            (quotes.iloc[:, :1], 310, ["market", "cost"]),
        ]:
            with self.subTest(expected=expected, sources=sources):
                provider = Mock()
                provider.download.side_effect = [response]
                provider.Ticker.side_effect = [SimpleNamespace(info={"longName": "A"}), RuntimeError("missing")]
                result = paper.get_paper_portfolio_handler(
                    get_current_user_id_fn=lambda: "user", load_portfolio_fn=lambda _: state,
                    yf_module=provider, jsonify_fn=lambda p: p,
                )
                rows = result["positions"]
                self.assertEqual([r["ticker"] for r in rows], ["AAA", "BBB"])
                self.assertEqual([r["price_source"] for r in rows], sources)
                self.assertEqual(sum(r["current_value"] for r in rows), expected)
                self.assertEqual(result["positions_value"], expected)
                self.assertEqual(result["total_value"], 99700 + expected)
