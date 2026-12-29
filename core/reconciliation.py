"""Read-only position comparisons. No API client, order writes or UI dependencies."""
from dataclasses import dataclass
from math import isfinite
from core.sizing import target_position


@dataclass(frozen=True)
class PositionCheck:
    symbol: str
    side: str
    target: float | None
    booked: float
    actual: float
    gap: float | None
    status: str
    top_up: float | None = None
    reason: str = ""

    @property
    def aligned(self):
        return self.status == "一致"


def compare_positions(totals, positions, book, pending, unconfirmed, wallet, equity, steps, rule,
                      eligible=None, blocked=(), locked=False):
    """Compare per direction. The managed book already includes reserved quantities."""
    actual = {}
    for p in positions:
        qty = abs(float(p.get("quantity", 0)))
        if not isfinite(qty):
            raise ValueError("持仓数量无效")
        if qty:
            key = (p["symbol"], p["side"])
            actual[key] = actual.get(key, 0) + qty
    rows = []
    for key in sorted(set(totals) | set(actual) | set(book) | set(pending) | set(unconfirmed)):
        symbol, side = key
        leg = totals.get(key, {})
        lead = float(leg.get("qty", 0))
        notional = float(leg.get("notional", 0))
        held = actual.get(key, 0)
        booked = float(book.get(key, 0))
        if not max(lead, held, booked) and key not in pending and key not in unconfirmed:
            continue
        tick, step = steps.get(symbol, (0, 0))
        target = None
        if not lead:
            target = 0.0
        elif all(isfinite(n) and n > 0 for n in (lead, notional, tick, step, wallet, equity)):
            target = target_position(notional, lead, side, leg.get("entry_wallet", wallet),
                                     equity, tick, step, rule)["target_qty"]
        gap = None if target is None else round(target - booked, 12)
        if key in unconfirmed:
            status = "待核实"
        elif key in pending:
            status = "挂单中"
        elif target is None:
            status = "数据不足"
        elif held and not booked:
            status = "账本外持仓"
        elif abs(held - booked) > 1e-10:
            status = "持仓有差异"
        elif abs(gap) > 1e-10:
            status = "低于目标" if gap > 0 else "高于目标"
        elif lead and target == 0:
            status = "不足一步"
        else:
            status = "一致"
        amount, reason = None, "数据不足"
        if key in unconfirmed or target is None:
            reason = status
        elif any(sym == symbol for sym, _ in pending):
            amount, reason = 0., "挂单中"
        elif locked or symbol in blocked:
            amount, reason = 0., "保护或委托限制"
        elif not getattr(rule, "rebalance", True):
            amount, reason = 0., "补差已关闭"
        elif any(sym == symbol and direction != side for sym, direction in actual):
            amount, reason = 0., "反向持仓"
        elif gap <= 0:
            amount, reason = 0., "无需补差"
        elif eligible is None:
            reason = "缺少批次快照"
        elif key not in eligible:
            amount, reason = 0., "无有效批次"
        else:
            lot = eligible[key]
            plan = target_position(lot["notional"], lot["qty"], side, lot.get("entry_wallet", wallet),
                                   equity, tick, step, rule)
            delta = round(plan["target_qty"] - booked, 12)
            if delta <= 0:
                amount, reason = 0., "有效目标已覆盖"
            elif delta * plan["limit"] < max(5., plan["target_notional"] * .05):
                amount, reason = 0., "未达补差门槛"
            else:
                amount, reason = delta, "待风控检查"
        rows.append(PositionCheck(symbol, side, target, booked, held, gap, status, amount, reason))
    return sorted(rows, key=lambda r: r.aligned)


def capture_positions(engine, positions, steps):
    """Freeze the inputs under the engine lock, so the UI never asks a broker for precision."""
    replay = getattr(engine, "_replay", None)
    totals = {k: dict(v) for k, v in getattr(replay, "totals", {}).items()}
    return dict(
        eligible=(engine._entry_groups(replay) if getattr(replay, "surviving", None) is not None
                  and engine._entry_limit() > 0 else totals if not engine._entry_limit() else None),
        blocked=(set(engine.protective_stops) | set(engine._cancel_retry)
                 | {symbol for symbol, _ in engine._liq_blocked}
                 | {k[0] for k in totals if engine.journal.awaiting_close(k[0])}),
        locked=bool(engine.risk_locked or not engine.orders_ready or engine.journal.active),
        totals=totals, positions=tuple(dict(p) for p in positions), book=dict(engine.filled),
        pending={(sym, engine._sym_side(p.side)) for sym, p in engine.pending.items()},
        unconfirmed=({(sym, intent["side"]) for sym, intent in engine.journal.active.items()}
                     | {(row["fill"]["symbol"], row["fill"]["side"])
                        for row in engine.journal.deferred.values()}
                     | {tuple(key.split("|")) for key in engine.journal.proof_errors}
                     | {(sym, row["side"]) for sym, row in engine.journal.residuals.items()}
                     | {(sym, row["side"]) for sym, row in engine.protective_stops.items()
                        if row["status"] != "已挂单"}),
        wallet=engine.lead_wallet or engine.rule.lead_balance or 0.0, steps=dict(steps),
    )
