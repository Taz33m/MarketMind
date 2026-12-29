import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import api as backend_api
from user_state_store import (
    PaperPortfolioSnapshot,
    load_portfolio as load_portfolio_db,
    reset_runtime_state,
    session_scope,
)


class UserStatePersistenceModeTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_root = self.tmpdir.name
        self.state_db_path = os.path.join(self.tmp_root, "user_state.db")
        self.original_state = {
            "BASE_DIR": backend_api.BASE_DIR,
            "DATABASE": backend_api.DATABASE,
            "DATABASE_URL": backend_api.DATABASE_URL,
            "PERSISTENCE_MODE": backend_api.PERSISTENCE_MODE,
            "USER_DATA_DIR": backend_api.USER_DATA_DIR,
            "PORTFOLIO_FILE": backend_api.PORTFOLIO_FILE,
            "NOTIFICATIONS_FILE": backend_api.NOTIFICATIONS_FILE,
            "PREDICTION_PORTFOLIO_FILE": backend_api.PREDICTION_PORTFOLIO_FILE,
            "ALLOW_LEGACY_USER_DATA_SEED": backend_api.ALLOW_LEGACY_USER_DATA_SEED,
            "verify_clerk_token": backend_api.verify_clerk_token,
        }

        reset_runtime_state()
        backend_api.BASE_DIR = self.tmp_root
        backend_api.DATABASE = os.path.join(self.tmp_root, "marketmind_test.db")
        backend_api.DATABASE_URL = f"sqlite:///{self.state_db_path}"
        backend_api.PERSISTENCE_MODE = "json"
        backend_api.USER_DATA_DIR = os.path.join(self.tmp_root, "user_data")
        backend_api.PORTFOLIO_FILE = os.path.join(self.tmp_root, "paper_portfolio.json")
        backend_api.NOTIFICATIONS_FILE = os.path.join(self.tmp_root, "notifications.json")
        backend_api.PREDICTION_PORTFOLIO_FILE = os.path.join(self.tmp_root, "prediction_portfolio.json")
        backend_api.ALLOW_LEGACY_USER_DATA_SEED = False
        backend_api.verify_clerk_token = lambda token: {
            "sub": token,
            "email": f"{token}@example.com",
            "username": token,
        }

        os.makedirs(backend_api.USER_DATA_DIR, exist_ok=True)
        backend_api._JWKS_CACHE.clear()
        backend_api.init_db()
        backend_api.app.testing = True
        self.client = backend_api.app.test_client()

    def tearDown(self):
        backend_api.BASE_DIR = self.original_state["BASE_DIR"]
        backend_api.DATABASE = self.original_state["DATABASE"]
        backend_api.DATABASE_URL = self.original_state["DATABASE_URL"]
        backend_api.PERSISTENCE_MODE = self.original_state["PERSISTENCE_MODE"]
        backend_api.USER_DATA_DIR = self.original_state["USER_DATA_DIR"]
        backend_api.PORTFOLIO_FILE = self.original_state["PORTFOLIO_FILE"]
        backend_api.NOTIFICATIONS_FILE = self.original_state["NOTIFICATIONS_FILE"]
        backend_api.PREDICTION_PORTFOLIO_FILE = self.original_state["PREDICTION_PORTFOLIO_FILE"]
        backend_api.ALLOW_LEGACY_USER_DATA_SEED = self.original_state["ALLOW_LEGACY_USER_DATA_SEED"]
        backend_api.verify_clerk_token = self.original_state["verify_clerk_token"]
        reset_runtime_state()
        self.tmpdir.cleanup()

    def _set_mode(self, mode):
        reset_runtime_state()
        backend_api.PERSISTENCE_MODE = mode

    def _auth_headers(self, user_id="user_a"):
        return {"Authorization": f"Bearer {user_id}"}

    def _user_file(self, user_id, filename):
        return os.path.join(backend_api.USER_DATA_DIR, user_id, filename)

    def _concurrency_databases(self):
        # The optional URL points only at CI's migrated, disposable Postgres.
        databases = [("json", ""), ("postgres", backend_api.DATABASE_URL)]
        if os.getenv("MARKETMIND_TEST_POSTGRES_URL"):
            databases.append(("postgres", os.environ["MARKETMIND_TEST_POSTGRES_URL"]))
        return databases

    def _smart_alert(self, prompt):
        from unittest.mock import patch
        with patch.object(backend_api.limiter, "enabled", False):
            return self.client.post("/notifications/smart", headers=self._auth_headers(), json={"prompt": prompt})

    def test_mm11_explicit_symbols_and_whole_word_aliases(self):
        from unittest.mock import patch
        with patch.object(backend_api.yf, "Ticker") as ticker:
            ticker.return_value.fast_info = {"last_price": 200}
            for name in ("AAPL", "Apple", "$aapl"):
                result = self._smart_alert(f"Notify me when {name} gains 5%")
                self.assertEqual(result.status_code, 200, result.get_json())
                rule = result.get_json()["alert"]
                self.assertEqual((rule["ticker"], rule["target_price"]), ("AAPL", 210))
            self.assertEqual(self._smart_alert("Email me if Apple gains 5%").get_json()["alert"]["ticker"], "AAPL")
            self.assertEqual(self._smart_alert("Notify me when it gains 5%").status_code, 400)
            self.assertEqual(self._smart_alert("AAPL or TSLA gains 5%").status_code, 400)

    def test_mm12_percentage_requires_a_valid_quote_and_dollars_do_not(self):
        from unittest.mock import patch
        with patch.object(backend_api.yf, "Ticker") as ticker:
            for price in (None, 0, float("nan"), float("inf")):
                ticker.return_value.fast_info = {"last_price": price}
                ticker.return_value.info = {}
                self.assertEqual(self._smart_alert("Tell me when TSLA drops 5%").status_code, 503)
            ticker.return_value.info = {"regularMarketPrice": 200}
            self.assertEqual(self._smart_alert("TSLA drops 5 %").get_json()["alert"]["target_price"], 190)
            self.assertEqual(self._smart_alert("TSLA -0.5%").get_json()["alert"]["target_price"], 199)
            self.assertEqual(self._smart_alert("TSLA drops some percent").status_code, 400)
            ticker.side_effect = RuntimeError("offline")
            self.assertEqual(self._smart_alert("TSLA drops 5%").status_code, 503)
            self.assertEqual(self._smart_alert("TSLA below $125").status_code, 200)
        saved = backend_api.load_notifications("user_a")
        self.assertEqual([r["target_price"] for r in saved["active"]], [190, 199, 125])

    def test_mm09_sell_uses_directory_then_exact_id_for_a_held_contract(self):
        from unittest.mock import Mock, patch
        import prediction_markets_fetcher as markets

        order = {"market_id": "held", "outcome": "Yes", "contracts": 1, "exchange": "limitless"}
        quote = {"id": "held", "question": "Held?", "is_open": True, "prices": {"Yes": 0.50}}
        directory = [quote]
        headers = self._auth_headers()
        sdk = Mock()
        sdk.return_value.fetch_market.return_value = Mock(
            id="held", is_open=True, question="Held?", prices={"Yes": 0.80}, close_time=None,
        )
        with patch.object(backend_api.limiter, "enabled", False), \
                patch.object(markets, "fetch_markets", side_effect=lambda ex, size: directory[:size]), \
                patch.dict(markets.EXCHANGE_CLASSES, {"limitless": sdk}):
            buy = self.client.post("/prediction-markets/buy", headers=headers, json={**order, "contracts": 2})
            self.assertEqual(buy.status_code, 200, buy.get_json())
            directory[:0] = [{"id": str(i)} for i in range(50)]
            quote["prices"]["Yes"] = 0.60
            sell = self.client.post("/prediction-markets/sell", headers=headers, json=order)
            self.assertEqual(sell.status_code, 200, sell.get_json())
            sdk.assert_not_called()
            directory.clear()
            sell = self.client.post("/prediction-markets/sell", headers=headers, json=order)
            self.assertEqual(sell.status_code, 200, sell.get_json())
            sdk.return_value.fetch_market.assert_called_once_with("held")
            state = backend_api.load_prediction_portfolio("user_a")
            self.assertEqual(state["positions"], {})
            self.assertAlmostEqual(state["cash"], 10000.40)

    def test_mm02_simultaneous_orders_cannot_spend_the_same_cash(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from unittest.mock import patch
        import uuid

        for mode, url in self._concurrency_databases():
            with self.subTest(mode=mode, database=url.split(":")[0]):
                self._set_mode(mode)
                backend_api.DATABASE_URL = url
                user = "parallel_" + uuid.uuid4().hex
                backend_api.load_prediction_portfolio(user)
                ready = Barrier(2, timeout=10)

                def quote(market, exchange):
                    ready.wait()
                    return {"id": market, "question": market, "is_open": True, "prices": {"Yes": 0.5}}

                def buy(market):
                    client = backend_api.app.test_client()
                    return client.post("/prediction-markets/buy", headers=self._auth_headers(user),
                                       json={"market_id": market, "outcome": "Yes", "contracts": 15000})

                with patch.object(backend_api, "pm_get_market", quote), \
                        patch.object(backend_api.limiter, "enabled", False), \
                        ThreadPoolExecutor(max_workers=2) as pool:
                    results = list(pool.map(buy, ["A", "B"]))
                self.assertEqual(sorted(r.status_code for r in results), [200, 400],
                                 [r.get_json() for r in results])
                state = backend_api.load_prediction_portfolio(user)
                self.assertEqual(state["cash"], 2500)
                self.assertEqual(len(state["trade_history"]), 1)
                self.assertEqual(len(state["positions"]), 1)

    def test_mm02_interleaved_prediction_orders_commit_once_and_never_oversell(self):
        from unittest.mock import patch

        limiter = patch.object(backend_api.limiter, "enabled", False)
        limiter.start()
        self.addCleanup(limiter.stop)
        for mode in ("json", "postgres", "dual"):
            with self.subTest(mode=mode):
                self._set_mode(mode)
                user_id = "orders_" + mode
                other = backend_api.app.test_client()
                nested = []

                def order(client, market, side="buy"):
                    return client.post("/prediction-markets/" + side, headers=self._auth_headers(user_id),
                                       json={"market_id": market, "outcome": "Yes", "contracts": 10})

                def quote(market, exchange):
                    if not nested:
                        nested.append(None)
                        nested[0] = order(other, "B")
                    return {"id": market, "question": market, "is_open": True, "prices": {"Yes": 0.5}}

                with patch.object(backend_api, "pm_get_market", quote):
                    self.assertEqual(order(self.client, "A").status_code, 200)
                    self.assertEqual(nested[0].status_code, 200)
                    state = backend_api.load_prediction_portfolio(user_id)
                    self.assertEqual(state["cash"], 9990)
                    self.assertEqual(set(state["positions"]), {"A::Yes", "B::Yes"})
                    self.assertEqual(len(state["trade_history"]), 2)

                    def quote_while_selling(market, exchange):
                        with patch.object(backend_api, "pm_get_market", quote):
                            nested.append(order(other, "A", "sell"))
                        return quote(market, exchange)

                    with patch.object(backend_api, "pm_get_market", quote_while_selling):
                        self.assertEqual(order(self.client, "A", "sell").status_code, 400)
                    self.assertEqual(nested[-1].status_code, 200)
                    state = backend_api.load_prediction_portfolio(user_id)
                    self.assertEqual(state["cash"], 9995)
                    self.assertEqual(set(state["positions"]), {"B::Yes"})
                    self.assertEqual(len(state["trade_history"]), 3)
                    if mode == "dual":
                        self.assertEqual(backend_api._load_prediction_portfolio_json(user_id)["cash"], 9995)

    def test_mm03_simultaneous_workers_move_a_rule_only_once(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from unittest.mock import patch
        import pandas as pd
        import uuid

        for mode, url in self._concurrency_databases():
            with self.subTest(mode=mode, database=url.split(":")[0]):
                self._set_mode(mode)
                backend_api.DATABASE_URL = url
                user = "alert_" + uuid.uuid4().hex
                rule = {"id": str(uuid.uuid4()), "ticker": "AAA", "condition": "above", "target_price": 100}
                backend_api.update_notifications(user, lambda state: state["active"].append(rule))
                ready = Barrier(2, timeout=10)

                def prices(*args, **kwargs):
                    ready.wait()
                    return pd.DataFrame({"Close": [101.]})

                with patch.object(backend_api.yf, "download", prices), ThreadPoolExecutor(max_workers=2) as pool:
                    list(pool.map(backend_api._check_alerts_for_user, [user, user]))
                state = backend_api.load_notifications(user)
                self.assertEqual(state["active"], [])
                self.assertEqual([item["alert_rule_id"] for item in state["triggered"]], [rule["id"]])

    def test_mm03_worker_preserves_new_rules_and_respects_deletions(self):
        import pandas as pd
        from types import SimpleNamespace
        from unittest.mock import patch

        limiter = patch.object(backend_api.limiter, "enabled", False)
        limiter.start()
        self.addCleanup(limiter.stop)
        for mode in ("json", "postgres", "dual"):
            with self.subTest(mode=mode):
                self._set_mode(mode)
                user_id = "alerts_" + mode
                headers = self._auth_headers(user_id)
                responses = []

                def add(ticker):
                    return self.client.post("/notifications", headers=headers,
                                            json={"ticker": ticker, "condition": "above", "target_price": 100})

                def prices(*args, **kwargs):
                    responses.append(add("BBB").status_code)
                    responses.append(self.client.delete("/notifications/" + cancelled, headers=headers).status_code)
                    return pd.DataFrame({("Close", "AAA"): [101.], ("Close", "CCC"): [102.]})

                with patch.object(backend_api.yf, "Ticker", return_value=SimpleNamespace(info={"regularMarketPrice": 99})), \
                     patch.object(backend_api.yf, "download", prices):
                    self.assertEqual(add("AAA").status_code, 201)
                    cancelled = add("CCC").get_json()["id"]
                    backend_api._check_alerts_for_user(user_id)
                self.assertEqual(responses, [201, 200])
                state = backend_api.load_notifications(user_id)
                self.assertEqual([r["ticker"] for r in state["active"]], ["BBB"])
                self.assertEqual(len(state["triggered"]), 1)
                self.assertIn("AAA", state["triggered"][0]["message"])
                if mode == "dual":
                    self.assertEqual(backend_api._load_notifications_json(user_id), state)

    def test_postgres_mode_routes_use_sql_storage_without_json_writes(self):
        self._set_mode("postgres")

        backend_api.save_notifications(
            {
                "active": [
                    {
                        "id": "legacy-alert",
                        "ticker": "AAPL",
                        "condition": "above",
                        "target_price": 200,
                    }
                ],
                "triggered": [
                    {
                        "id": "legacy-trigger",
                        "message": "AAPL crossed the threshold",
                        "seen": False,
                        "timestamp": "2026-03-10T15:00:00+00:00",
                    }
                ],
            },
            "user_a",
        )

        add_resp = self.client.post("/watchlist/AAPL", headers=self._auth_headers("user_a"))
        self.assertEqual(add_resp.status_code, 201)
        self.assertEqual(
            self.client.get("/watchlist", headers=self._auth_headers("user_a")).get_json(),
            ["AAPL"],
        )
        self.assertEqual(
            self.client.get("/watchlist", headers=self._auth_headers("user_b")).get_json(),
            [],
        )

        notifications = self.client.get("/notifications", headers=self._auth_headers("user_a")).get_json()
        self.assertEqual(len(notifications), 1)
        self.assertEqual(notifications[0]["ticker"], "AAPL")

        triggered_before = self.client.get(
            "/notifications/triggered?all=true",
            headers=self._auth_headers("user_a"),
        ).get_json()
        self.assertEqual(len(triggered_before), 1)
        self.assertFalse(triggered_before[0]["seen"])

        unseen = self.client.get(
            "/notifications/triggered",
            headers=self._auth_headers("user_a"),
        ).get_json()
        self.assertEqual(len(unseen), 1)

        triggered_after = self.client.get(
            "/notifications/triggered?all=true",
            headers=self._auth_headers("user_a"),
        ).get_json()
        self.assertTrue(triggered_after[0]["seen"])

        self.assertFalse(os.path.exists(self._user_file("user_a", "watchlist.json")))
        self.assertFalse(os.path.exists(self._user_file("user_a", "notifications.json")))
        self.assertEqual(backend_api._iter_user_ids(), ["user_a", "user_b"])

    def test_dual_mode_mirrors_watchlist_and_portfolio_to_json(self):
        self._set_mode("dual")

        backend_api.save_watchlist(["msft", "AAPL", "MSFT"], "user_a")
        self.assertEqual(backend_api.load_watchlist("user_a"), ["AAPL", "MSFT"])

        watchlist_path = self._user_file("user_a", "watchlist.json")
        self.assertTrue(os.path.exists(watchlist_path))
        with open(watchlist_path, "r", encoding="utf-8") as handle:
            self.assertEqual(json.load(handle), ["AAPL", "MSFT"])

        portfolio = {
            "cash": 99500.0,
            "starting_cash": 100000.0,
            "positions": {"AAPL": {"shares": 5, "avg_cost": 100.0}},
            "options_positions": {},
            "transactions": [
                {
                    "date": "2026-03-10",
                    "type": "BUY",
                    "ticker": "AAPL",
                    "shares": 5,
                    "price": 100.0,
                    "total": 500.0,
                }
            ],
            "trade_history": [
                {
                    "type": "BUY",
                    "ticker": "AAPL",
                    "shares": 5,
                    "price": 100.0,
                    "total": 500.0,
                    "timestamp": "2026-03-10T15:00:00+00:00",
                }
            ],
        }

        backend_api.save_portfolio_with_snapshot(portfolio, "user_a")

        portfolio_path = self._user_file("user_a", "paper_portfolio.json")
        self.assertTrue(os.path.exists(portfolio_path))
        with open(portfolio_path, "r", encoding="utf-8") as handle:
            mirrored = json.load(handle)
        self.assertEqual(mirrored["cash"], 99500.0)
        self.assertIn("AAPL", mirrored["positions"])

        with session_scope(backend_api.DATABASE_URL) as session:
            loaded = load_portfolio_db(session, "user_a")
            snapshot_count = (
                session.query(PaperPortfolioSnapshot)
                .filter_by(clerk_user_id="user_a")
                .count()
            )

        self.assertEqual(loaded["cash"], 99500.0)
        self.assertEqual(loaded["positions"]["AAPL"]["shares"], 5.0)
        self.assertEqual(len(loaded["trade_history"]), 1)
        self.assertEqual(snapshot_count, 1)

    def test_postgres_mode_can_resave_triggered_notifications_with_same_id(self):
        self._set_mode("postgres")

        payload = {
            "active": [],
            "triggered": [
                {
                    "id": "smoke-trigger-static-id",
                    "message": "Smoke triggered alert",
                    "seen": False,
                    "timestamp": "2026-03-13T05:00:00+00:00",
                }
            ],
        }

        backend_api.save_notifications(payload, "user_a")
        backend_api.save_notifications(payload, "user_a")

        alerts = self.client.get(
            "/notifications/triggered?all=true",
            headers=self._auth_headers("user_a"),
        ).get_json()

        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["message"], "Smoke triggered alert")
        self.assertFalse(alerts[0]["seen"])

    def test_postgres_mode_scopes_legacy_triggered_ids_per_user(self):
        self._set_mode("postgres")

        payload = {
            "active": [],
            "triggered": [
                {
                    "id": "shared-legacy-id",
                    "message": "Scoped alert",
                    "seen": False,
                    "timestamp": "2026-03-13T05:00:00+00:00",
                }
            ],
        }

        backend_api.save_notifications(payload, "user_a")
        backend_api.save_notifications(payload, "user_b")

        alerts_a = self.client.get(
            "/notifications/triggered?all=true",
            headers=self._auth_headers("user_a"),
        ).get_json()
        alerts_b = self.client.get(
            "/notifications/triggered?all=true",
            headers=self._auth_headers("user_b"),
        ).get_json()

        self.assertEqual(len(alerts_a), 1)
        self.assertEqual(len(alerts_b), 1)
        self.assertEqual(alerts_a[0]["message"], "Scoped alert")
        self.assertEqual(alerts_b[0]["message"], "Scoped alert")


if __name__ == "__main__":
    unittest.main()
