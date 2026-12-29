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

    def history(self, period, state, quotes=None):
        from datetime import date, datetime, timedelta

        class Today(date):
            @classmethod
            def today(cls):
                return cls(2025, 4, 2)

        return paper.get_paper_history_handler(
            get_current_user_id_fn=lambda: "user", load_portfolio_fn=lambda _: state,
            yf_module=SimpleNamespace(download=lambda *a, **kw: pd.DataFrame() if quotes is None else quotes),
            jsonify_fn=lambda p: p, request_obj=SimpleNamespace(args={"period": period}),
            date_cls=Today, datetime_cls=datetime, timedelta_cls=timedelta,
        )

    def test_mm13_option_cash_flows_and_open_contract_marks(self):
        symbol = "AAA250418C00100000"
        buy = dict(type="BUY_OPTION", ticker=symbol, timestamp="2025-03-31T13:00:00", shares=1, total=200)
        sell = dict(buy, type="SELL_OPTION", total=400, timestamp="2025-04-02T15:00:00")
        state = {"trade_history": [buy, sell], "transactions": []}
        quotes = pd.DataFrame({"Close": [2., 3., 4.]}, index=pd.date_range("2025-03-31", periods=3))
        self.assertEqual(self.history("1w", state, quotes)["values"], [100000, 100100, 100200])
        self.assertEqual(self.history("1d", state)["values"], [100000, 100200])
        equity = dict(type="BUY", ticker="AAA", date="2025-01-02", shares=1, total=100)
        state["transactions"].append(equity)
        state["trade_history"].insert(0, equity)
        self.assertEqual(self.history("1w", state)["summary"]["end_value"], 100200)
        state["trade_history"].pop()
        result = self.history("1w", state)
        self.assertEqual(result["values"][-1], 100000)
        self.assertIn(symbol, result["estimated_tickers"])
        self.assertEqual(self.history("1w", state, quotes.iloc[:0])["values"][-1], 100000)

    def test_mm14_day_and_week_limit_daily_observations(self):
        state = {"transactions": [dict(type="BUY", ticker="AAA", date="2025-01-02", shares=1, total=100)]}
        for period, start, count in [("1d", "2025-04-01", 2), ("1w", "2025-03-26", 8), ("1m", "2025-03-03", 31)]:
            result = self.history(period, state)
            self.assertEqual((result["dates"][0], result["dates"][-1]), (start, "2025-04-02"))
            self.assertEqual(len(result["values"]), count)
        self.assertEqual(self.history("typo", state)[1], 400)

    def test_mm13_sql_trade_events_reconcile_with_portfolio_cash(self):
        from datetime import datetime, timezone
        import tempfile
        from user_state_store import execute_paper_trade_transaction, load_portfolio, session_scope, reset_runtime_state
        with tempfile.TemporaryDirectory() as tmp:
            url = f"sqlite:///{tmp}/ledger.sqlite"
            try:
                for day, action, price in [(1, "BUY_OPTION", 2.), (2, "SELL_OPTION", 4.)]:
                    execute_paper_trade_transaction(
                        url, "test", action=action, symbol="AAA250418C00100000", quantity=1, price=price,
                        occurred_at=datetime(2025, 4, day, 15, tzinfo=timezone.utc),
                    )
                with session_scope(url) as session:
                    state = load_portfolio(session, "test")
                self.assertEqual(state["cash"], 100200)
                self.assertEqual(self.history("1d", state)["values"], [100000, state["cash"]])
            finally:
                reset_runtime_state()
