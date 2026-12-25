"""Entry-only capacity. Neither the wallet basis nor the exit ledger is scaled."""
from math import isfinite

from core.sizing import entry_step, floor_step, parse_multiplier
from simulation.broker import MemoryBroker


def _positive(raw):
    value = float(raw)
    if not isfinite(value) or value <= 0:
        raise ValueError("保证金数据无效")
    return value


def _committed(engine, positions, leverage, symbol, reference):
    """Count filled size and unfilled remainders separately, even for the same symbol."""
    broker = engine.executor.binance
    simulated = isinstance(broker, MemoryBroker)
    used = 0.0
    for row in positions:
        name = row["symbol"]
        size = abs(float(row["quantity"]))
        if not size:
            continue
        _positive(size)
        size = min(size, engine.managed_book(name, row["side"]))
        if not size:
            continue
        # Recovered simulation fills can have a known size and no entry price.
        fallback = reference if simulated and name == symbol else None
        mark = _positive(row.get("mark_price") or engine._live_marks.get(name)
                         or row.get("entry_price") or fallback)
        lev = leverage if simulated else min(leverage, _positive(row.get("leverage")))
        used += size * mark / lev
    orders = broker.get_open_orders(strict=True)
    if not isinstance(orders, list):
        raise ValueError("无法确认挂单")
    for order in orders:
        name = order["symbol"]
        pending = engine.pending.get(name)
        if not pending or str(order["order_id"]) != str(pending.order_id):
            continue
        quantity = _positive(order["quantity"])
        executed = float(order.get("executed", 0))
        if not 0 <= executed <= quantity:
            raise ValueError("无法确认成交量")
        lev = min(leverage, _positive(pending.leverage)) if pending else leverage
        used += (quantity - executed) * _positive(order["price"]) / lev
    return used


def fit_entry(engine, symbol, qty, price, positions, *, market=False):
    """Limit each new order to remaining margin, account availability and venue filters."""
    broker = engine.executor.binance
    leverage = _positive(engine.rule.leverage)
    multiple = parse_multiplier(engine.rule.copy_multiplier)
    simulated = isinstance(broker, MemoryBroker)
    price = _positive(price)
    mark = _positive((engine._live_marks.get(symbol) or price) if simulated
                     else broker.get_mark_price(symbol))
    cost_price = max(mark, price)
    qty = engine.limits.fit(engine, symbol, _positive(qty), cost_price, positions)
    if qty <= 0:
        return 0.0
    if simulated:
        step = entry_step(broker, symbol)
        minimum, maximum, min_value = step, float("inf"), 0
    else:
        step, minimum, maximum, min_value = broker.entry_filters(symbol, market=market)
    budget = _positive(engine.rule.my_equity)
    if engine.margin_budget:
        budget = min(budget, _positive(engine.margin_budget))
    used = _committed(engine, positions, leverage, symbol, cost_price)
    if engine.rule.margin_type.upper() != "CROSSED" and engine.margin_budget:
        # Apply existing isolated collateral and realized-loss constraints BEFORE
        # the final lot and minimum-notional checks, including on market chases.
        isolated = engine.margin_used(positions, strict=True)
        lost = float(engine.realized_loss or 0.0)
        if not isfinite(isolated) or not isfinite(lost):
            raise ValueError("逐仓占用或亏损无效")
        used = max(used, isolated) + max(0.0, lost)
    room = budget - used
    if not simulated:
        # Available balance is already net of other account activity and reservations.
        # Do not subtract them a second time.
        balance = broker.get_balance()
        free = float(balance["available_balance"])
        if not isfinite(free):
            raise ValueError("无法核实可用余额")
        room = min(room, free)
    room = max(0.0, room)
    fit = floor_step(min(qty, maximum, room * leverage / cost_price), step)
    if fit < minimum or fit * (mark if market else price) < min_value:
        engine.log.warning("%s 跟单 %d× · 杠杆 %g× · 剩余保证金 %.4f USDT，数量或名义不足，跳过",
                           symbol, multiple, leverage, room)
        return 0.0
    if fit + step * 1e-8 < qty:
        engine.log.warning("%s 跟单 %d× · 杠杆 %g× · 需 %.4f / 可用 %.4f USDT，按额度缩量 %g → %g",
                           symbol, multiple, leverage, qty * cost_price / leverage, room, qty, fit)
    return fit
