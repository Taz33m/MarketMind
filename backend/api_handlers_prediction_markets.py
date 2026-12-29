from __future__ import annotations

from flask import jsonify
from datetime import datetime
import logging
import math
import uuid


def list_prediction_markets_handler(
    *,
    request_obj,
    pm_search_markets_fn,
    pm_fetch_markets_fn,
    jsonify_fn=jsonify,
    log_api_error_fn,
    logger=logging.getLogger("marketmind_api"),
):
    try:
        exchange = request_obj.args.get('exchange', 'polymarket')
        limit = request_obj.args.get('limit', 50, type=int)
        search = request_obj.args.get('search', '').strip()

        if limit < 1 or limit > 200:
            return jsonify_fn({"error": "Limit must be between 1 and 200"}), 400

        if search:
            markets = pm_search_markets_fn(search, exchange, limit)
        else:
            markets = pm_fetch_markets_fn(exchange, limit)

        return jsonify_fn({
            "exchange": exchange,
            "count": len(markets),
            "markets": markets,
        })
    except Exception as exc:
        log_api_error_fn(logger, '/prediction-markets', exc)
        return jsonify_fn({"error": f"Failed to fetch prediction markets: {str(exc)}"}), 500


def list_prediction_exchanges_handler(*, pm_get_exchanges_fn, jsonify_fn=jsonify):
    return jsonify_fn(pm_get_exchanges_fn())


def get_prediction_market_handler(
    market_id,
    *,
    request_obj,
    pm_get_market_fn,
    jsonify_fn=jsonify,
    log_api_error_fn,
    logger=logging.getLogger("marketmind_api"),
):
    try:
        exchange = request_obj.args.get('exchange', 'polymarket')
        market = pm_get_market_fn(market_id, exchange)
        if not market:
            return jsonify_fn({"error": "Market not found"}), 404
        return jsonify_fn(market)
    except Exception as exc:
        log_api_error_fn(logger, f'/prediction-markets/{market_id}', exc)
        return jsonify_fn({"error": "Failed to fetch market details"}), 500


def analyze_prediction_market_handler(
    *,
    request_obj,
    analyze_prediction_market_fn,
    error_cls,
    jsonify_fn=jsonify,
    log_api_error_fn,
    logger=logging.getLogger("marketmind_api"),
):
    try:
        if not request_obj.is_json:
            return jsonify_fn({"error": "Request must be JSON"}), 400

        data = request_obj.get_json() or {}
        market_id = str(data.get('market_id') or '').strip() or None
        market_url = str(data.get('market_url') or '').strip() or None
        exchange = str(data.get('exchange') or 'polymarket').strip() or 'polymarket'

        payload = analyze_prediction_market_fn(
            market_id=market_id,
            market_url=market_url,
            exchange=exchange,
        )
        return jsonify_fn(payload)
    except error_cls as exc:
        body = {"error": str(exc), **exc.payload}
        return jsonify_fn(body), exc.status_code
    except Exception as exc:
        log_api_error_fn(logger, '/prediction-markets/analyze', exc)
        return jsonify_fn({"error": "Failed to analyze prediction market"}), 500


def get_prediction_portfolio_handler(
    *,
    get_current_user_id_fn,
    load_prediction_portfolio_fn,
    pm_get_prices_fn,
    jsonify_fn=jsonify,
    log_api_error_fn,
    logger=logging.getLogger("marketmind_api"),
):
    try:
        user_id = get_current_user_id_fn()
        portfolio = load_prediction_portfolio_fn(user_id)
        positions = portfolio.get("positions", {})
        positions_list = []
        total_positions_value = 0

        for pos_key, pos in positions.items():
            market_id = pos.get("market_id", "")
            outcome = pos.get("outcome", "")
            exchange = pos.get("exchange", "polymarket")
            contracts = pos["contracts"]
            avg_cost = pos["avg_cost"]
            question = pos.get("question", "Unknown Market")

            current_price = avg_cost
            prices = pm_get_prices_fn(market_id, exchange)
            quoted = prices is not None and prices.get(outcome) is not None
            if quoted:
                current_price = prices[outcome]

            current_value = contracts * current_price
            cost_basis = contracts * avg_cost
            total_pl = current_value - cost_basis
            total_pl_percent = (total_pl / cost_basis * 100) if cost_basis > 0 else 0
            total_positions_value += current_value

            positions_list.append({
                "position_key": pos_key,
                "exchange": exchange,
                "price_source": "market" if quoted else "cost",
                "market_id": market_id,
                "question": question,
                "outcome": outcome,
                "contracts": contracts,
                "avg_cost": round(avg_cost, 4),
                "current_price": round(current_price, 4),
                "current_value": round(current_value, 2),
                "cost_basis": round(cost_basis, 2),
                "total_pl": round(total_pl, 2),
                "total_pl_percent": round(total_pl_percent, 2),
            })

        total_value = portfolio["cash"] + total_positions_value
        starting_cash = portfolio.get("starting_cash", 10000.0)
        total_pl = total_value - starting_cash
        total_return = (total_pl / starting_cash * 100) if starting_cash > 0 else 0

        return jsonify_fn({
            "cash": round(portfolio["cash"], 2),
            "positions_value": round(total_positions_value, 2),
            "total_value": round(total_value, 2),
            "starting_value": starting_cash,
            "total_pl": round(total_pl, 2),
            "total_return": round(total_return, 2),
            "positions": positions_list,
        })
    except Exception as exc:
        log_api_error_fn(logger, '/prediction-markets/portfolio', exc)
        return jsonify_fn({"error": "Failed to load prediction portfolio"}), 500


class InvalidOrder(ValueError):
    pass


def _fill_order(portfolio, *, side, market_id, outcome, contracts, exchange, question, price):
    key = f"{market_id}::{outcome}"
    position = portfolio["positions"].get(key)
    if position and position.get("exchange", "polymarket") != exchange:
        raise InvalidOrder("This position belongs to another exchange")
    held = position["contracts"] if position else 0
    avg_cost = position["avg_cost"] if position else 0
    amount = contracts * price
    if side == "BUY":
        if amount > portfolio["cash"]:
            raise InvalidOrder(f"Insufficient cash. Need ${amount:.2f}, have ${portfolio['cash']:.2f}")
        portfolio["positions"][key] = {
            "market_id": market_id, "outcome": outcome, "exchange": exchange,
            "question": question, "contracts": held + contracts,
            "avg_cost": (held * avg_cost + amount) / (held + contracts),
        }
        portfolio["cash"] -= amount
    else:
        if held < contracts:
            raise InvalidOrder(f"Not enough contracts. Have {held:g}, trying to sell {contracts:g}")
        if held == contracts:
            del portfolio["positions"][key]
        else:
            position["contracts"] -= contracts
        portfolio["cash"] += amount

    trade = {
        "id": str(uuid.uuid4()), "type": side, "market_id": market_id,
        "question": question, "outcome": outcome, "exchange": exchange,
        "contracts": contracts, "price": price, "total": round(amount, 4),
        "timestamp": datetime.now().isoformat(),
    }
    if side == "SELL":
        trade["profit"] = round(amount - contracts * avg_cost, 4)
    portfolio["trade_history"].append(trade)
    return trade


def trade_prediction_contract_handler(
    side, *, request_obj, get_current_user_id_fn, pm_get_market_fn,
    update_portfolio_fn, log_api_error_fn, jsonify_fn=jsonify,
    logger=logging.getLogger("marketmind_api"),
):
    try:
        user_id = get_current_user_id_fn()
        data = request_obj.get_json()
        market_id = data["market_id"]
        outcome = data["outcome"]
        contracts = float(data["contracts"])
        exchange = data.get("exchange", "polymarket").lower()
        if not math.isfinite(contracts) or contracts <= 0:
            raise InvalidOrder("Contracts must be positive")

        # Never hold the account lock while waiting for an exchange.
        market = pm_get_market_fn(market_id, exchange)
        if not market:
            return jsonify_fn({"error": "Market not found"}), 404
        if not market["is_open"]:
            raise InvalidOrder("Market is closed for trading")
        if outcome not in market["prices"]:
            raise InvalidOrder(f"No quote for outcome '{outcome}'")
        price = market["prices"][outcome]
        if price is None or not 0 < float(price) < 1:
            raise InvalidOrder(f"Cannot trade at price {price}")
        price = float(price)
        trade = update_portfolio_fn(user_id, lambda portfolio: _fill_order(
            portfolio, side=side, market_id=market_id, outcome=outcome, contracts=contracts,
            exchange=exchange, question=market["question"], price=price,
        ))
        verb = "Bought" if side == "BUY" else "Sold"
        return jsonify_fn({
            "success": True,
            "message": f"{verb} {contracts:g} '{outcome}' contracts at ${price:.4f} each",
            **({"total_cost": round(contracts * price, 2)} if side == "BUY" else {"profit": round(trade["profit"], 2)}),
        }), 200
    except InvalidOrder as exc:
        return jsonify_fn({"error": str(exc)}), 400
    except Exception as exc:
        log_api_error_fn(logger, f"/prediction-markets/{side.lower()}", exc)
        return jsonify_fn({"error": f"Failed to execute {side.lower()} order"}), 500


def get_prediction_trade_history_handler(*, get_current_user_id_fn, load_prediction_portfolio_fn, jsonify_fn=jsonify):
    portfolio = load_prediction_portfolio_fn(get_current_user_id_fn())
    return jsonify_fn(portfolio.get('trade_history', [])[-50:])


def reset_prediction_portfolio_handler(*, get_current_user_id_fn, update_portfolio_fn, jsonify_fn=jsonify):
    user_id = get_current_user_id_fn()
    new_portfolio = {
        'cash': 10000.0,
        'starting_cash': 10000.0,
        'positions': {},
        'trade_history': [],
    }
    update_portfolio_fn(user_id, lambda state: state.update(new_portfolio), reset=True)
    return jsonify_fn({
        'success': True,
        'message': 'Prediction markets portfolio reset to starting state',
        'starting_cash': 10000.0,
    })
