from __future__ import annotations

from flask import jsonify
import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime
import logging
import math
import re


OPTION_CONTRACT_PATTERN = re.compile(
    r"^(?P<underlying>[A-Z]{1,6})(?P<expiration>\d{6})(?P<option_type>[CP])(?P<strike>\d{8})$"
)
MAX_OPTION_CONTRACTS_PER_ORDER = 1_000


class OptionOrderValidationError(ValueError):
    pass


class OptionQuoteUnavailableError(RuntimeError):
    pass


def _finite_positive_number(value, field_name):
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise OptionOrderValidationError(f"{field_name} must be a finite positive number") from exc
    if not math.isfinite(number) or number <= 0:
        raise OptionOrderValidationError(f"{field_name} must be a finite positive number")
    return number


def _normalize_option_order(data):
    payload = data if isinstance(data, dict) else {}
    contract_symbol = str(payload.get("contractSymbol") or "").strip().upper()
    if not OPTION_CONTRACT_PATTERN.fullmatch(contract_symbol):
        raise OptionOrderValidationError("contractSymbol must be a valid OCC option symbol")

    raw_quantity = payload.get("quantity")
    if isinstance(raw_quantity, bool):
        raise OptionOrderValidationError("quantity must be a positive whole number")
    quantity_number = _finite_positive_number(raw_quantity, "quantity")
    if not quantity_number.is_integer() or quantity_number > MAX_OPTION_CONTRACTS_PER_ORDER:
        raise OptionOrderValidationError(
            f"quantity must be a whole number between 1 and {MAX_OPTION_CONTRACTS_PER_ORDER}"
        )

    displayed_price = _finite_positive_number(payload.get("price"), "price")
    return contract_symbol, int(quantity_number), displayed_price


def resolve_option_market_price(contract_symbol, side, *, yf_module=yf):
    try:
        option_ticker = yf_module.Ticker(contract_symbol)
        info = option_ticker.info or {}
    except Exception as exc:
        raise OptionQuoteUnavailableError(
            f"No executable market quote is available for {contract_symbol}"
        ) from exc
    preferred_fields = (
        ("ask", "regularMarketPrice", "lastPrice", "bid")
        if side == "buy"
        else ("bid", "regularMarketPrice", "lastPrice", "ask")
    )
    candidates = [info.get(field) for field in preferred_fields]

    try:
        candidates.append((option_ticker.fast_info or {}).get("last_price"))
    except Exception:
        pass

    try:
        history = option_ticker.history(period="1d")
        if not history.empty:
            candidates.append(history["Close"].iloc[-1])
    except Exception:
        pass

    for candidate in candidates:
        try:
            price = float(candidate)
        except (TypeError, ValueError):
            continue
        if math.isfinite(price) and price > 0:
            return price
    raise OptionQuoteUnavailableError(f"No executable market quote is available for {contract_symbol}")


def _resolve_server_option_price(resolve_option_price_fn, contract_symbol, side):
    try:
        candidate = float(resolve_option_price_fn(contract_symbol, side))
    except OptionQuoteUnavailableError:
        raise
    except Exception as exc:
        raise OptionQuoteUnavailableError(
            f"No executable market quote is available for {contract_symbol}"
        ) from exc
    if not math.isfinite(candidate) or candidate <= 0:
        raise OptionQuoteUnavailableError(
            f"No executable market quote is available for {contract_symbol}"
        )
    return candidate


def optimize_paper_portfolio_handler(
    *,
    request_obj,
    get_current_user_id_fn,
    load_portfolio_fn,
    optimize_portfolio_fn,
    error_cls,
    jsonify_fn=jsonify,
):
    user_id = get_current_user_id_fn()
    portfolio = load_portfolio_fn(user_id)
    payload = request_obj.get_json(silent=True) or {}
    try:
        result = optimize_portfolio_fn(
            portfolio,
            method=payload.get("method"),
            use_predictions=payload.get("use_predictions", True),
            lookback_days=payload.get("lookback_days"),
            max_weight=payload.get("max_weight"),
        )
        return jsonify_fn(result)
    except error_cls as exc:
        return jsonify_fn({"error": str(exc), **exc.payload}), exc.status_code


def _positive_price(value):
    try:
        price = float(value)
    except (ValueError, TypeError):
        return None
    return price if math.isfinite(price) and price > 0 else None


def _equity_rows(positions, yf_module, pd_module, logger):
    if not positions:
        return []
    try:
        data = yf_module.download(list(positions), period="2d")
        prices = data.get("Close") if not data.empty else None
        if isinstance(prices, pd_module.Series) and len(positions) == 1:
            prices = prices.to_frame(name=next(iter(positions)))
    except Exception as exc:
        logger.warning("Failed to fetch equity quotes: %s", exc)
        prices = None

    rows = []
    for ticker, position in positions.items():
        shares = float(position["shares"])
        avg_cost = float(position["avg_cost"])
        series = prices.get(ticker) if isinstance(prices, pd_module.DataFrame) else None
        price = _positive_price(series.iloc[-1]) if series is not None and len(series) else None
        previous = _positive_price(series.iloc[-2]) if series is not None and len(series) > 1 else None
        source = "market" if price else "cost"
        if not price:
            price = avg_cost
            previous = price
        previous = previous or price
        company_name = "N/A"
        if source == "market":
            try:
                company_name = yf_module.Ticker(ticker).info.get("longName", "N/A")
            except Exception as exc:
                logger.warning("No name for %s: %s", ticker, exc)
        rows.append({
            "ticker": ticker, "company_name": company_name, "shares": shares,
            "avg_cost": round(avg_cost, 2), "price_source": source,
            "current_price": round(price, 2), "current_value": round(shares * price, 2),
            "cost_basis": round(shares * avg_cost, 2),
            "total_pl": round(shares * (price - avg_cost), 2),
            "total_pl_percent": round(100 * (price - avg_cost) / avg_cost, 2) if avg_cost else 0,
            "daily_pl": round(shares * (price - previous), 2),
            "daily_pl_percent": round(100 * (price - previous) / previous, 2) if previous else 0,
            "isOption": False,
        })
    return rows


def get_paper_portfolio_handler(
    *,
    get_current_user_id_fn,
    load_portfolio_fn,
    jsonify_fn=jsonify,
    yf_module=yf,
    pd_module=pd,
    logger=logging.getLogger("marketmind_api"),
):
    user_id = get_current_user_id_fn()
    portfolio = load_portfolio_fn(user_id)
    positions = portfolio.get('positions', {})
    options_positions = portfolio.get('options_positions', {})

    positions_list = _equity_rows(positions, yf_module, pd_module, logger)
    total_positions_value = sum(row["current_value"] for row in positions_list)

    options_positions_list = []
    for contract_symbol, pos in options_positions.items():
        current_price = float(pos['avg_cost'])
        fetched_successfully = False

        try:
            opt_ticker = yf_module.Ticker(contract_symbol)
            hist = opt_ticker.history(period='1d')
            if not hist.empty:
                quote = _positive_price(hist['Close'].iloc[-1])
                if quote:
                    current_price = quote
                    fetched_successfully = True

            if not fetched_successfully:
                info = opt_ticker.info
                live_val = info.get('bid') or info.get('ask') or info.get('regularMarketPrice') or info.get('lastPrice')
                if _positive_price(live_val):
                    current_price = float(live_val)
                    fetched_successfully = True

            if not fetched_successfully:
                fast_val = opt_ticker.fast_info.get('last_price')
                if _positive_price(fast_val):
                    current_price = float(fast_val)
                    fetched_successfully = True
        except Exception as exc:
            logger.warning(f'Could not fetch live price for option {contract_symbol}: {exc}')

        current_value = pos['quantity'] * current_price * 100
        cost_basis = pos['quantity'] * pos['avg_cost'] * 100
        total_pl = current_value - cost_basis
        total_pl_percent = (total_pl / cost_basis * 100) if cost_basis > 0 else 0

        options_positions_list.append({
            'ticker': contract_symbol,
            'company_name': contract_symbol,
            'shares': pos['quantity'],
            'avg_cost': round(pos['avg_cost'], 2),
            'current_price': round(current_price, 2),
            'current_value': round(current_value, 2),
            'cost_basis': round(cost_basis, 2),
            'total_pl': round(total_pl, 2),
            'total_pl_percent': round(total_pl_percent, 2),
            'daily_pl': 0,
            'daily_pl_percent': 0,
            'price_source': 'market' if fetched_successfully else 'cost',
            'isOption': True,
        })

    total_options_value = sum(row["current_value"] for row in options_positions_list)
    total_portfolio_value = portfolio['cash'] + total_positions_value + total_options_value
    starting_cash = portfolio.get('starting_cash', 100000.0)
    total_pl = total_portfolio_value - starting_cash
    total_return = (total_pl / starting_cash * 100) if starting_cash > 0 else 0

    return jsonify_fn({
        'cash': round(portfolio['cash'], 2),
        'positions_value': round(total_positions_value, 2),
        'options_value': round(total_options_value, 2),
        'total_value': round(total_portfolio_value, 2),
        'starting_value': starting_cash,
        'total_pl': round(total_pl, 2),
        'total_return': round(total_return, 2),
        'positions': positions_list,
        'options_positions': options_positions_list,
    })


def buy_stock_handler(
    *,
    request_obj,
    get_current_user_id_fn,
    load_portfolio_fn,
    save_portfolio_with_snapshot_fn,
    execute_trade_fn=None,
    trade_error_cls=(),
    jsonify_fn=jsonify,
    yf_module=yf,
    log_api_error_fn,
    logger=logging.getLogger("marketmind_api"),
    datetime_cls=datetime,
):
    user_id = get_current_user_id_fn()
    try:
        data = request_obj.get_json(silent=True) or {}
        ticker = data.get('ticker', '').upper()
        shares = _finite_positive_number(data.get('shares'), 'shares')
        stock = yf_module.Ticker(ticker)
        info = stock.info
        price = info.get('regularMarketPrice')
        if price is None or not math.isfinite(float(price)) or float(price) <= 0:
            price = info.get('previousClose', 0)
        if price is None or not math.isfinite(float(price)) or float(price) <= 0:
            return jsonify_fn({'error': f'Could not get price for {ticker}'}), 404
        price = float(price)
        timestamp = datetime_cls.now()
        if execute_trade_fn is not None:
            execution = execute_trade_fn(
                user_id,
                action='BUY',
                symbol=ticker,
                quantity=shares,
                price=price,
                occurred_at=timestamp,
            )
            if execution is not None:
                return jsonify_fn({
                    'success': True,
                    'message': f'Bought {shares} shares of {ticker} at ${price:.2f}',
                }), 200

        portfolio = load_portfolio_fn(user_id)
        total_cost = shares * price
        if total_cost > portfolio['cash']:
            return jsonify_fn({'error': f'Insufficient cash. Need ${total_cost:.2f}, have ${portfolio["cash"]:.2f}'}), 400
        pos = portfolio['positions'].get(ticker, {'shares': 0, 'avg_cost': 0})
        new_total_shares = pos['shares'] + shares
        new_avg_cost = ((pos['avg_cost'] * pos['shares']) + total_cost) / new_total_shares
        portfolio['positions'][ticker] = {'shares': new_total_shares, 'avg_cost': new_avg_cost}
        portfolio['cash'] -= total_cost
        trade = {
            'type': 'BUY',
            'ticker': ticker,
            'shares': shares,
            'price': price,
            'total': total_cost,
            'timestamp': timestamp.isoformat(),
        }
        portfolio['trade_history'].append(trade)
        portfolio['transactions'].append({
            'date': timestamp.strftime('%Y-%m-%d'),
            'type': 'BUY',
            'ticker': ticker,
            'shares': shares,
            'price': price,
            'total': total_cost,
        })
        save_portfolio_with_snapshot_fn(portfolio, user_id)
        return jsonify_fn({'success': True, 'message': f'Bought {shares} shares of {ticker} at ${price:.2f}'}), 200
    except OptionOrderValidationError as exc:
        return jsonify_fn({'error': str(exc)}), 400
    except trade_error_cls as exc:
        return jsonify_fn({'error': str(exc)}), getattr(exc, 'status_code', 400)
    except Exception as exc:
        log_api_error_fn(logger, '/paper/buy', exc)
        return jsonify_fn({'error': 'Failed to execute buy order'}), 500


def sell_stock_handler(
    *,
    request_obj,
    get_current_user_id_fn,
    load_portfolio_fn,
    save_portfolio_with_snapshot_fn,
    execute_trade_fn=None,
    trade_error_cls=(),
    jsonify_fn=jsonify,
    yf_module=yf,
    log_api_error_fn,
    logger=logging.getLogger("marketmind_api"),
    datetime_cls=datetime,
):
    user_id = get_current_user_id_fn()
    try:
        data = request_obj.get_json(silent=True) or {}
        ticker = data.get('ticker', '').upper()
        shares = _finite_positive_number(data.get('shares'), 'shares')
        stock = yf_module.Ticker(ticker)
        info = stock.info
        price = info.get('regularMarketPrice')
        if price is None or not math.isfinite(float(price)) or float(price) <= 0:
            price = info.get('previousClose', 0)
        if price is None or not math.isfinite(float(price)) or float(price) <= 0:
            return jsonify_fn({'error': f'Could not get price for {ticker}'}), 404
        price = float(price)
        timestamp = datetime_cls.now()
        if execute_trade_fn is not None:
            execution = execute_trade_fn(
                user_id,
                action='SELL',
                symbol=ticker,
                quantity=shares,
                price=price,
                occurred_at=timestamp,
            )
            if execution is not None:
                profit = execution.get('profit') or 0
                return jsonify_fn({
                    'success': True,
                    'message': f'Sold {shares} shares of {ticker} at ${price:.2f}',
                    'profit': round(profit, 2),
                }), 200

        portfolio = load_portfolio_fn(user_id)
        pos = portfolio['positions'].get(ticker)
        if not pos or pos['shares'] < shares:
            available = pos.get('shares', 0) if pos else 0
            return jsonify_fn({'error': f'Not enough shares. You have {available}, trying to sell {shares}'}), 400
        proceeds = shares * price
        profit = proceeds - (shares * pos['avg_cost'])
        pos['shares'] -= shares
        if pos['shares'] == 0:
            del portfolio['positions'][ticker]
        portfolio['cash'] += proceeds
        trade = {
            'type': 'SELL',
            'ticker': ticker,
            'shares': shares,
            'price': price,
            'total': proceeds,
            'profit': profit,
            'timestamp': timestamp.isoformat(),
        }
        portfolio['trade_history'].append(trade)
        portfolio['transactions'].append({
            'date': timestamp.strftime('%Y-%m-%d'),
            'type': 'SELL',
            'ticker': ticker,
            'shares': shares,
            'price': price,
            'total': proceeds,
        })
        save_portfolio_with_snapshot_fn(portfolio, user_id)
        return jsonify_fn({'success': True, 'message': f'Sold {shares} shares of {ticker} at ${price:.2f}', 'profit': round(profit, 2)}), 200
    except OptionOrderValidationError as exc:
        return jsonify_fn({'error': str(exc)}), 400
    except trade_error_cls as exc:
        return jsonify_fn({'error': str(exc)}), getattr(exc, 'status_code', 400)
    except Exception as exc:
        log_api_error_fn(logger, '/paper/sell', exc)
        return jsonify_fn({'error': 'Failed to execute sell order'}), 500


def buy_option_handler(
    *,
    request_obj,
    get_current_user_id_fn,
    load_portfolio_fn,
    save_portfolio_with_snapshot_fn,
    resolve_option_price_fn,
    execute_trade_fn=None,
    trade_error_cls=(),
    jsonify_fn=jsonify,
    datetime_cls=datetime,
):
    user_id = get_current_user_id_fn()
    try:
        contract_symbol, quantity, _displayed_price = _normalize_option_order(
            request_obj.get_json(silent=True)
        )
        price = _resolve_server_option_price(resolve_option_price_fn, contract_symbol, "buy")
        timestamp = datetime_cls.now()
        if execute_trade_fn is not None:
            execution = execute_trade_fn(
                user_id,
                action='BUY_OPTION',
                symbol=contract_symbol,
                quantity=quantity,
                price=price,
                occurred_at=timestamp,
            )
            if execution is not None:
                return jsonify_fn({
                    'success': True,
                    'message': f'Bought {quantity} {contract_symbol} contract(s) at ${price:.2f}',
                }), 200

        portfolio = load_portfolio_fn(user_id)
        total_cost = quantity * price * 100
        if total_cost > portfolio['cash']:
            return jsonify_fn({'error': f'Insufficient cash. Need ${total_cost:.2f}, have ${portfolio["cash"]:.2f}'}), 400
        pos = portfolio['options_positions'].get(contract_symbol, {'quantity': 0, 'avg_cost': 0})
        new_total_quantity = pos['quantity'] + quantity
        new_avg_cost = ((pos['avg_cost'] * pos['quantity']) + (price * quantity)) / new_total_quantity
        portfolio['options_positions'][contract_symbol] = {'quantity': new_total_quantity, 'avg_cost': new_avg_cost}
        portfolio['cash'] -= total_cost
        trade = {
            'type': 'BUY_OPTION',
            'ticker': contract_symbol,
            'shares': quantity,
            'price': price,
            'total': total_cost,
            'timestamp': timestamp.isoformat(),
        }
        portfolio['trade_history'].append(trade)
        save_portfolio_with_snapshot_fn(portfolio, user_id)
        return jsonify_fn({'success': True, 'message': f'Bought {quantity} {contract_symbol} contract(s) at ${price:.2f}'}), 200
    except OptionOrderValidationError as exc:
        return jsonify_fn({'error': str(exc)}), 400
    except OptionQuoteUnavailableError as exc:
        return jsonify_fn({'error': str(exc)}), 503
    except trade_error_cls as exc:
        return jsonify_fn({'error': str(exc)}), getattr(exc, 'status_code', 400)
    except Exception:
        return jsonify_fn({'error': 'Failed to execute option buy order'}), 500


def sell_option_handler(
    *,
    request_obj,
    get_current_user_id_fn,
    load_portfolio_fn,
    save_portfolio_with_snapshot_fn,
    resolve_option_price_fn,
    execute_trade_fn=None,
    trade_error_cls=(),
    jsonify_fn=jsonify,
    datetime_cls=datetime,
):
    user_id = get_current_user_id_fn()
    try:
        contract_symbol, quantity, _displayed_price = _normalize_option_order(
            request_obj.get_json(silent=True)
        )
        price = _resolve_server_option_price(resolve_option_price_fn, contract_symbol, "sell")
        timestamp = datetime_cls.now()
        if execute_trade_fn is not None:
            execution = execute_trade_fn(
                user_id,
                action='SELL_OPTION',
                symbol=contract_symbol,
                quantity=quantity,
                price=price,
                occurred_at=timestamp,
            )
            if execution is not None:
                profit = execution.get('profit') or 0
                return jsonify_fn({
                    'success': True,
                    'message': f'Sold {quantity} {contract_symbol} contract(s) at ${price:.2f}',
                    'profit': round(profit, 2),
                }), 200

        portfolio = load_portfolio_fn(user_id)
        pos = portfolio['options_positions'].get(contract_symbol)
        if not pos or pos['quantity'] < quantity:
            available = pos.get('quantity', 0) if pos else 0
            return jsonify_fn({'error': f'Not enough contracts. You have {available}, trying to sell {quantity}'}), 400
        proceeds = quantity * price * 100
        profit = proceeds - (quantity * pos['avg_cost'] * 100)
        pos['quantity'] -= quantity
        if pos['quantity'] == 0:
            del portfolio['options_positions'][contract_symbol]
        portfolio['cash'] += proceeds
        trade = {
            'type': 'SELL_OPTION',
            'ticker': contract_symbol,
            'shares': quantity,
            'price': price,
            'total': proceeds,
            'profit': profit,
            'timestamp': timestamp.isoformat(),
        }
        portfolio['trade_history'].append(trade)
        save_portfolio_with_snapshot_fn(portfolio, user_id)
        return jsonify_fn({'success': True, 'message': f'Sold {quantity} {contract_symbol} contract(s) at ${price:.2f}', 'profit': round(profit, 2)}), 200
    except OptionOrderValidationError as exc:
        return jsonify_fn({'error': str(exc)}), 400
    except OptionQuoteUnavailableError as exc:
        return jsonify_fn({'error': str(exc)}), 503
    except trade_error_cls as exc:
        return jsonify_fn({'error': str(exc)}), getattr(exc, 'status_code', 400)
    except Exception:
        return jsonify_fn({'error': 'Failed to execute option sell order'}), 500


def _empty_portfolio_history():
    return {'dates': [], 'values': [], 'summary': {}}


def _history_window(period, *, today, first_tx_date, date_cls, timedelta_cls):
    period_offsets = {
        '1d': timedelta_cls(days=1),
        '1w': timedelta_cls(days=7),
        '1m': timedelta_cls(days=30),
        '3m': timedelta_cls(days=90),
        '1y': timedelta_cls(days=365),
    }
    if period in period_offsets:
        start_date = today - period_offsets[period]
    elif period == 'ytd':
        start_date = date_cls(today.year, 1, 1)
    else:
        start_date = first_tx_date
    return max(min(start_date, today), first_tx_date), today


def _history_transactions(portfolio):
    """Use one authoritative stream per asset class in both JSON and SQL accounts."""
    ledger = portfolio.get("transactions") or []
    trades = portfolio.get("trade_history") or []
    equities = [tx for tx in ledger if tx.get("type") in {"BUY", "SELL"}]
    if not equities:
        equities = [tx for tx in trades if tx.get("type") in {"BUY", "SELL"}]
    options = [tx for tx in trades if tx.get("type") in {"BUY_OPTION", "SELL_OPTION"}]
    if not options:
        options = [tx for tx in ledger if tx.get("type") in {"BUY_OPTION", "SELL_OPTION"}]
    normalized = []
    for tx in equities + options:
        # Premium quotes are per share. Cash totals already include the multiplier.
        units = float(tx["shares"]) * (100 if tx["type"].endswith("_OPTION") else 1)
        normalized.append({
            **tx, "type": tx["type"].removesuffix("_OPTION"), "shares": units,
            "date": str(tx.get("date") or tx.get("timestamp"))[:10],
        })
    return sorted(normalized, key=lambda tx: tx["date"])


def _normalize_close_prices(close_prices_raw, *, all_tickers, hist_index, pd_module, np_module):
    if isinstance(close_prices_raw, pd_module.Series):
        return pd_module.DataFrame({all_tickers[0]: close_prices_raw})
    if isinstance(close_prices_raw, (float, np_module.float64)):
        return pd_module.DataFrame({all_tickers[0]: [close_prices_raw]}, index=hist_index)
    return close_prices_raw


def _apply_equity_transaction(cash, positions, transaction, costs=None):
    tx_type = transaction.get('type')
    if tx_type not in {'BUY', 'SELL'}:
        return cash
    shares = float(transaction['shares'])
    total = float(transaction['total'])
    ticker = transaction['ticker']
    direction = 1 if tx_type == 'BUY' else -1
    previous_units = positions.get(ticker, 0)
    positions[ticker] = previous_units + direction * shares
    if costs is not None and direction == 1 and positions[ticker] > 0:
        costs[ticker] = (costs.get(ticker, 0) * previous_units + total) / positions[ticker]
    return cash - total if tx_type == 'BUY' else cash + total


def _starting_ledger(transactions, *, start_date, datetime_cls, cash):
    costs = {}
    positions = {}
    for transaction in transactions:
        tx_date = datetime_cls.strptime(transaction['date'], '%Y-%m-%d').date()
        if tx_date < start_date:
            cash = _apply_equity_transaction(cash, positions, transaction, costs)
    return cash, positions, costs


def _positions_value(positions, close_prices, *, costs, as_of, pd_module, estimated):
    total = 0.0
    for ticker, units in positions.items():
        if units <= 0:
            continue
        price = None
        if ticker in close_prices.columns:
            price = _positive_price(close_prices[ticker].asof(pd_module.Timestamp(as_of)))
        if price is None:
            estimated.add(ticker)
            price = costs[ticker]
        total += units * price
    return total


def _transactions_by_date(transactions, *, start_date, end_date, datetime_cls):
    grouped = {}
    for transaction in transactions:
        tx_date = datetime_cls.strptime(transaction['date'], '%Y-%m-%d').date()
        if start_date <= tx_date <= end_date:
            grouped.setdefault(tx_date, []).append(transaction)
    return grouped


def _build_daily_portfolio_values(
    *,
    transactions,
    start_date,
    end_date,
    initial_cash,
    initial_positions,
    costs,
    estimated,
    close_prices,
    datetime_cls,
    pd_module,
):
    grouped = _transactions_by_date(
        transactions,
        start_date=start_date,
        end_date=end_date,
        datetime_cls=datetime_cls,
    )
    current_cash = initial_cash
    current_positions = initial_positions.copy()
    values = []
    for day in pd_module.date_range(start=start_date, end=end_date, freq='D'):
        for transaction in grouped.get(day.date(), []):
            current_cash = _apply_equity_transaction(current_cash, current_positions, transaction, costs)
        holdings_value = _positions_value(
            current_positions,
            close_prices,
            costs=costs, estimated=estimated, as_of=day,
            pd_module=pd_module,
        )
        values.append({'date': day.strftime('%Y-%m-%d'), 'value': holdings_value + current_cash})
    return values


def _annualized_return(return_cumulative, *, num_days):
    if num_days <= 0:
        return return_cumulative
    if num_days < 365:
        return return_cumulative * (365.0 / num_days)
    return ((1 + (return_cumulative / 100)) ** (365.0 / num_days) - 1) * 100


def _history_summary(*, period, start_date, end_date, start_value, end_value):
    wealth_generated = end_value - start_value
    if start_value in (None, 0):
        return_cumulative = 0 if wealth_generated == 0 else float('inf')
    else:
        return_cumulative = (wealth_generated / start_value) * 100
    return_annualized = _annualized_return(
        return_cumulative,
        num_days=(end_date - start_date).days,
    )
    return {
        'period': period,
        'start_date': start_date.strftime('%Y-%m-%d'),
        'end_date': end_date.strftime('%Y-%m-%d'),
        'start_value': round(start_value, 2),
        'end_value': round(end_value, 2),
        'wealth_generated': round(wealth_generated, 2),
        'return_cumulative_pct': round(return_cumulative, 2),
        'return_annualized_pct': round(return_annualized, 2),
    }


def get_paper_history_handler(
    *,
    request_obj,
    get_current_user_id_fn,
    load_portfolio_fn,
    jsonify_fn=jsonify,
    yf_module=yf,
    pd_module=pd,
    np_module=np,
    logger=logging.getLogger("marketmind_api"),
    datetime_cls=datetime,
    date_cls,
    timedelta_cls,
):
    user_id = get_current_user_id_fn()
    portfolio = load_portfolio_fn(user_id)
    period = request_obj.args.get('period', 'ytd').lower()
    if period not in {'1d', '1w', '1m', '3m', '1y', 'ytd', 'all', 'max'}:
        return jsonify_fn({'error': 'Unsupported portfolio history period.'}), 400
    transactions = _history_transactions(portfolio)
    if not transactions:
        return jsonify_fn(_empty_portfolio_history())
    try:
        first_tx_date = datetime_cls.strptime(transactions[0]['date'], '%Y-%m-%d').date()
    except (IndexError, ValueError):
        return jsonify_fn(_empty_portfolio_history())

    start_date, end_date = _history_window(
        period,
        today=date_cls.today(),
        first_tx_date=first_tx_date,
        date_cls=date_cls,
        timedelta_cls=timedelta_cls,
    )
    all_tickers = sorted({tx["ticker"] for tx in transactions})
    try:
        hist_data = yf_module.download(all_tickers, start=start_date - timedelta_cls(days=7), end=end_date + timedelta_cls(days=1))
    except Exception as exc:
        logger.warning("Portfolio history quotes unavailable: %s", exc)
        hist_data = pd_module.DataFrame()

    try:
        close_prices_raw = hist_data.get('Close')
        if hist_data.empty or close_prices_raw is None or (len(all_tickers) > 1 and isinstance(close_prices_raw, pd_module.Series)):
            close_prices = pd_module.DataFrame()
        else:
            close_prices = _normalize_close_prices(
                close_prices_raw, all_tickers=all_tickers, hist_index=hist_data.index,
                pd_module=pd_module, np_module=np_module,
            ).sort_index()
            close_prices.index = pd_module.to_datetime(close_prices.index).tz_localize(None)
        estimated = set()
        initial_cash, initial_positions, costs = _starting_ledger(
            transactions,
            start_date=start_date,
            datetime_cls=datetime_cls,
            cash=float(portfolio.get("starting_cash", 100000)),
        )
        start_value = initial_cash + _positions_value(
            initial_positions,
            close_prices,
            costs=costs, estimated=estimated, as_of=start_date,
            pd_module=pd_module,
        )
        portfolio_values = _build_daily_portfolio_values(
            transactions=transactions,
            start_date=start_date,
            end_date=end_date,
            initial_cash=initial_cash,
            initial_positions=initial_positions,
            costs=costs, estimated=estimated,
            close_prices=close_prices,
            datetime_cls=datetime_cls,
            pd_module=pd_module,
        )

        end_value = portfolio_values[-1]['value'] if portfolio_values else start_value
        summary = _history_summary(
            period=period,
            start_date=start_date,
            end_date=end_date,
            start_value=start_value,
            end_value=end_value,
        )
        return jsonify_fn({
            'dates': [pv['date'] for pv in portfolio_values],
            'values': [round(pv['value'], 2) for pv in portfolio_values],
            'summary': summary,
            'estimated_tickers': sorted(estimated),
        })
    except Exception as exc:
        logger.error(f'Error in /paper/history: {exc}')
        return jsonify_fn({'error': f'Failed to build history: {str(exc)}'}), 500


def get_trade_history_handler(*, get_current_user_id_fn, load_portfolio_fn, jsonify_fn=jsonify):
    portfolio = load_portfolio_fn(get_current_user_id_fn())
    return jsonify_fn(portfolio.get('trade_history', [])[-50:])


def reset_portfolio_handler(*, get_current_user_id_fn, save_portfolio_with_snapshot_fn, jsonify_fn=jsonify):
    user_id = get_current_user_id_fn()
    new_portfolio = {
        'cash': 100000.0,
        'starting_cash': 100000.0,
        'positions': {},
        'options_positions': {},
        'transactions': [],
        'trade_history': [],
    }
    save_portfolio_with_snapshot_fn(new_portfolio, user_id, reset_snapshots=True)
    return jsonify_fn({
        'success': True,
        'message': 'Portfolio reset to starting state',
        'starting_cash': new_portfolio['starting_cash'],
    })
