from __future__ import annotations

from flask import jsonify
import yfinance as yf
import uuid
from datetime import datetime
import re
import logging
import math


def handle_notifications_handler(
    *,
    request_obj,
    get_current_user_id_fn,
    load_notifications_fn,
    update_notifications_fn,
    jsonify_fn=jsonify,
    yf_module=yf,
    uuid_module=uuid,
    datetime_cls=datetime,
):
    user_id = get_current_user_id_fn()
    if request_obj.method == 'POST':
        try:
            data = request_obj.get_json()
            if not data or 'ticker' not in data or 'condition' not in data or 'target_price' not in data:
                return jsonify_fn({"error": "Missing required fields (ticker, condition, target_price)"}), 400

            try:
                stock = yf_module.Ticker(data['ticker']).info
                if stock.get('regularMarketPrice') is None:
                    return jsonify_fn({"error": f"Invalid ticker: {data['ticker']}"}), 400
            except Exception:
                return jsonify_fn({"error": f"Invalid ticker: {data['ticker']}"}), 400

            new_alert = {
                "id": str(uuid_module.uuid4()),
                "ticker": data['ticker'].upper(),
                "condition": data['condition'],
                "target_price": float(data['target_price']),
                "created_at": datetime_cls.now().isoformat(),
            }
            update_notifications_fn(user_id, lambda state: state["active"].append(new_alert))
            return jsonify_fn(new_alert), 201
        except Exception as exc:
            return jsonify_fn({"error": str(exc)}), 500

    return jsonify_fn(load_notifications_fn(user_id).get('active', []))


def _alert_ticker(prompt, regex):
    aliases = {
        'apple': 'AAPL', 'tesla': 'TSLA', 'microsoft': 'MSFT',
        'nvidia': 'NVDA', 'amazon': 'AMZN', 'google': 'GOOGL',
        'bitcoin': 'BTC-USD', 'meta': 'META', 'netflix': 'NFLX',
        'ai': 'NVDA', 'artificial intelligence': 'NVDA',
        'sp500': '^GSPC', 'market': '^GSPC',
    }
    stop = set("""
        ME MY I WE US THE IS AT ON IN TO FOR OF BY AN UP DO GO OR IF BE ARE IT AS HI LO NEW OLD
        BIG BUY SELL ALERT NOTIFY TELL SHOW WHEN WHAT WHERE HOW WHY WHO DROP FALL RISE GAIN TODAY
        NEWS REPORT DATA INFO THIS THAT THESE THOSE DROPS FALLS RISES GAINS DOWN ABOVE BELOW PRICE
        HITS GOES AND STOCK THAN UNDER LESS MORE DAY A SEND EMAIL
    """.split())
    marked = regex.findall(r'\$([A-Za-z]{1,5}(?:[.-][A-Za-z]{1,4})?)\b', prompt)
    symbols = {s.upper() for s in marked}
    if not symbols:
        symbols = {word for word in regex.findall(r'\b[A-Z]{1,5}(?:[.-][A-Z]{1,4})?\b', prompt)
                   if word not in stop and word.lower() not in aliases}
    if not symbols:
        symbols = {symbol for name, symbol in aliases.items()
                   if regex.search(r'\b' + regex.escape(name) + r'\b', prompt.lower())}
    return next(iter(symbols)) if len(symbols) == 1 else None


def _alert_quote(provider, ticker):
    try:
        stock = provider.Ticker(ticker)
    except Exception:
        return None
    for attr, key in (("fast_info", "last_price"), ("info", "regularMarketPrice")):
        try:
            price = float(getattr(stock, attr).get(key))
            if math.isfinite(price) and price > 0:
                return price
        except Exception:
            continue
    return None


def create_smart_alert_handler(
    *,
    request_obj,
    get_current_user_id_fn,
    load_notifications_fn,
    update_notifications_fn=None,
    save_notifications_fn=None,
    jsonify_fn=jsonify,
    yf_module=yf,
    uuid_module=uuid,
    datetime_cls=datetime,
    logger=logging.getLogger("marketmind_api"),
    re_module=re,
):
    try:
        user_id = get_current_user_id_fn()
        data = request_obj.json
        prompt = data.get('prompt', '').strip()

        prompt_lower = prompt.lower()
        detected_ticker = _alert_ticker(prompt, re_module)
        if not detected_ticker:
            return jsonify_fn({
                'error': 'Please specify one asset, such as "Apple", "TSLA", or "Bitcoin".'
            }), 400

        alert_type = 'price'
        condition = 'above'
        target_price = 0.0

        if any(x in prompt_lower for x in ['news', 'earnings', 'report', 'releasing', 'announce', 'article', 'headline']):
            alert_type = 'news'
            condition = 'news_release'
            target_price = 0
        else:
            is_drop = any(x in prompt_lower for x in ['drop', 'fall', 'below', 'less', 'under', 'loss', 'down', 'crash'])
            pct_match = re_module.search(r'([+-]?(?:\d+(?:\.\d+)?|\.\d+))\s*(?:%|percent\b)', prompt_lower)
            if not pct_match and ('%' in prompt or re_module.search(r'\bpercent\b', prompt_lower)):
                return jsonify_fn({"error": "Specify a numeric percentage change."}), 400
            if pct_match and pct_match.group(1).startswith('-'):
                is_drop = True
            condition = 'below' if is_drop else 'above'

            price_match = re_module.search(r'\$\s?(\d+(?:\.\d+)?)', prompt)
            number_match = re_module.search(r'\b(\d+(?:\.\d+)?)\b', prompt)
            absolute = price_match or number_match
            if pct_match or not absolute:
                pct = abs(float(pct_match.group(1))) if pct_match else 1.0
                if not math.isfinite(pct) or pct <= 0 or (is_drop and pct >= 100):
                    return jsonify_fn({"error": "Invalid percentage change."}), 400
                current_price = _alert_quote(yf_module, detected_ticker)
                if current_price is None:
                    return jsonify_fn({"error": "Current price unavailable. Retry or specify a dollar target."}), 503
                target_price = current_price * (1 + (-pct if is_drop else pct) / 100)
            else:
                target_price = float(absolute.group(1))
            if not math.isfinite(target_price) or target_price <= 0:
                return jsonify_fn({"error": "Invalid target price."}), 400

        new_alert = {
            "id": str(uuid_module.uuid4()),
            "ticker": detected_ticker,
            "condition": condition,
            "target_price": target_price,
            "type": alert_type,
            "prompt": prompt,
            "active": True,
            "created_at": datetime_cls.now().isoformat(),
        }

        if update_notifications_fn is not None:
            update_notifications_fn(user_id, lambda state: state["active"].append(new_alert))
        else:
            notifications = load_notifications_fn(user_id)
            notifications["active"].append(new_alert)
            save_notifications_fn(notifications, user_id)

        return jsonify_fn({
            'message': 'Smart alert created successfully',
            'interpretation': f"Watching {detected_ticker} for {condition} events.",
            'alert': new_alert,
        })
    except Exception as exc:
        logger.error(f"Smart Alert Error: {exc}")
        return jsonify_fn({'error': str(exc)}), 500


def _remove(state, collection, alert_id):
    state[collection] = [alert for alert in state[collection] if alert["id"] != alert_id]


def delete_notification_handler(alert_id, *, get_current_user_id_fn, update_notifications_fn, jsonify_fn=jsonify):
    update_notifications_fn(get_current_user_id_fn(), lambda state: _remove(state, "active", alert_id))
    return jsonify_fn({"message": "Alert deleted"}), 200


def get_triggered_notifications_handler(
    *, request_obj, get_current_user_id_fn, load_notifications_fn, update_notifications_fn, jsonify_fn=jsonify,
):
    user_id = get_current_user_id_fn()
    if request_obj.method == "GET":
        if request_obj.args.get("all") == "true":
            return jsonify_fn(load_notifications_fn(user_id).get("triggered", []))

        def mark_seen(state):
            unseen = [alert for alert in state["triggered"] if not alert.get("seen")]
            for alert in unseen:
                alert["seen"] = True
            return unseen

        return jsonify_fn(update_notifications_fn(user_id, mark_seen))

    alert_id = request_obj.args.get("id")
    if alert_id:
        update_notifications_fn(user_id, lambda state: _remove(state, "triggered", alert_id))
    else:
        update_notifications_fn(user_id, lambda state: state["triggered"].clear())
    return jsonify_fn({"message": "Triggered alerts cleared"}), 200


def delete_triggered_notification_handler(alert_id, *, get_current_user_id_fn, update_notifications_fn, jsonify_fn=jsonify):
    update_notifications_fn(get_current_user_id_fn(), lambda state: _remove(state, "triggered", alert_id))
    return jsonify_fn({"message": "Alert dismissed"}), 200
