from __future__ import annotations

import time

import yfinance as yf
import uuid
from datetime import datetime
import logging


def check_alerts_for_user(
    user_id,
    *,
    load_notifications_fn,
    update_notifications_fn,
    yf_module=yf,
    logger=logging.getLogger("marketmind_api"),
    uuid_module=uuid,
    datetime_cls=datetime,
):
    notifications_data = load_notifications_fn(user_id)
    if not notifications_data["active"]:
        return

    active_alerts_copy = [a for a in notifications_data["active"] if a.get("active", True)]
    if not active_alerts_copy:
        return
    tickers_to_check = list(set([alert["ticker"] for alert in active_alerts_copy]))

    try:
        data = yf_module.download(tickers_to_check, period="1d")
        if data.empty:
            logger.warning("Price check: yfinance returned no data.")
            return

        current_prices = data["Close"].iloc[-1]
        matches = {}

        for alert in active_alerts_copy:
            try:
                if alert.get("type") == "news":
                    try:
                        ticker_obj = yf_module.Ticker(alert["ticker"])
                        news_items = ticker_obj.news
                        if news_items:
                            latest_news = news_items[0]
                            pub_time = latest_news.get("providerPublishTime")
                            if pub_time:
                                pub_dt = datetime_cls.fromtimestamp(pub_time)
                                if (datetime_cls.now() - pub_dt).total_seconds() < 86400:
                                    triggered_alert = {
                                        "id": str(uuid_module.uuid4()),
                                        "message": f"NEWS: {latest_news.get('title')} ({alert['ticker']})",
                                        "seen": False,
                                        "timestamp": datetime_cls.now().isoformat(),
                                    }
                                    matches[alert["id"]] = triggered_alert
                    except Exception as news_err:
                        logger.error("News check error: %s", news_err)
                    continue

                if len(tickers_to_check) == 1:
                    current_price = float(current_prices)
                else:
                    current_price = float(current_prices.get(alert["ticker"], 0))

                if current_price == 0:
                    continue

                target_price = alert["target_price"]
                condition_met = False
                message = ""

                if alert["condition"] == "below" and current_price < target_price:
                    condition_met = True
                    message = (
                        f"{alert['ticker']} is now ${current_price:.2f} "
                        f"(below your target of ${target_price:.2f})"
                    )
                elif alert["condition"] == "above" and current_price > target_price:
                    condition_met = True
                    message = (
                        f"{alert['ticker']} is now ${current_price:.2f} "
                        f"(above your target of ${target_price:.2f})"
                    )

                if condition_met:
                    logger.info("Triggering alert for %s", alert["ticker"])
                    triggered_alert = {
                        "id": str(uuid_module.uuid4()),
                        "message": message,
                        "seen": False,
                        "timestamp": datetime_cls.now().isoformat(),
                    }
                    matches[alert["id"]] = triggered_alert
            except Exception as exc:
                logger.error("Error checking alert for %s: %s", alert["ticker"], exc)

        if matches:
            def apply_matches(current):
                keep = []
                moved = 0
                for rule in current["active"]:
                    rule_id = rule["id"]
                    if rule_id not in matches or not rule.get("active", True):
                        keep.append(rule)
                        continue
                    current["triggered"].append({**matches[rule_id], "alert_rule_id": rule_id})
                    moved += 1
                current["active"] = keep
                return moved

            moved = update_notifications_fn(user_id, apply_matches)
            logger.info("Triggered and moved %s alerts.", moved)
    except Exception as exc:
        logger.error("Failed to check all alert prices: %s", exc)


def check_alerts(*, iter_user_ids_fn, check_alerts_for_user_fn, logger=logging.getLogger("marketmind_api")):
    logger.info("Running price alert check...")
    for user_id in iter_user_ids_fn():
        try:
            check_alerts_for_user_fn(user_id)
        except Exception as exc:
            logger.error("Alert check failed for user %s: %s", user_id, exc)


def run_scheduler(*, schedule_module, check_alerts_fn, time_module=time):
    schedule_module.every(1).minutes.do(check_alerts_fn)
    while True:
        schedule_module.run_pending()
        time_module.sleep(1)
