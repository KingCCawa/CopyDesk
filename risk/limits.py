"""Pre-trade limits in quote currency. Zero disables an optional cap."""
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Limits:
    per_symbol: float = 0
    total: float = 0
    leverage: int = 125

    @classmethod
    def parse(cls, data):
        caps = [float(data.get(k, 0)) for k in ("symbol_limit", "total_limit")]
        lev = int(data.get("leverage_limit", 125))
        if not all(isfinite(x) and x >= 0 for x in caps) or not 1 <= lev <= 125:
            raise ValueError("名义金额上限需非负，杠杆上限需在 1 到 125 之间")
        return cls(*caps, lev)

    def fit(self, engine, symbol, quantity, price, positions, *, reasons=None):
        # Diagnostics only. Reuse the exact prices and account reads used by the limit.
        if reasons is None:
            reasons = []
        if engine.rule.leverage > self.leverage or not isfinite(price) or price <= 0:
            reasons.append("超过杠杆上限" if engine.rule.leverage > self.leverage else "价格待核实")
            return 0
        if not self.per_symbol and not self.total:
            return quantity
        broker = engine.executor.binance
        if positions is None:
            positions = broker.get_positions()
        orders = broker.get_open_orders(strict=True)
        if orders is None:
            reasons.append("挂单待核实")
            return 0
        used = {}
        for row in [*positions, *orders]:
            name = row["symbol"]
            size = max(0, abs(float(row["quantity"])) - float(row.get("executed", 0)))
            mark = float(row.get("mark_price") or row.get("price")
                         or row.get("entry_price") or row.get("stop_price") or 0)
            if not isfinite(mark) or mark <= 0:
                reasons.append("价格待核实")
                return 0
            used[name] = used.get(name, 0) + mark * size
        total_room = self.total - sum(used.values()) if self.total else float("inf")
        symbol_room = self.per_symbol - used.get(symbol, 0) if self.per_symbol else float("inf")
        room = min(total_room, symbol_room)
        price = max(price, float(engine._live_marks.get(symbol, 0)))
        from core.sizing import entry_step, floor_step
        fit = min(quantity, floor_step(max(0, room / price), entry_step(broker, symbol)))
        if fit < quantity:
            reasons.append("总敞口上限" if total_room <= symbol_room else "单品种上限")
        return fit
