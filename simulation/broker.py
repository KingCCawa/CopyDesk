from __future__ import annotations
import time
from typing import Any
class MemoryBroker:
    """内存交易所：dry-run 的模拟撮合，也是全部引擎自检的下单端。

    三种模式必须分清，混用会让「模拟仓一挂就成交」，等于骗人：

    - `unfilled=True`：任何单都不成交（测「挂了但没成交」的路径）；
    - `auto_fill=True`（默认）：限价单**立即按限价成交**。这是给自检用的
      确定性行为 —— 测的是引擎逻辑，不是撮合；
    - `auto_fill=False`：真实撮合语义。先挂进 `open_orders`，每轮用标记价
      `match_orders()` 判断能否成交：买单要 `mark <= 限价`、卖单要
      `mark >= 限价`。dry-run 界面必须用这个，否则「更优价」永远等不到
      也能成交，看着像是捡钱。
    """

    def __init__(self, unfilled: bool = False, fail_orders: bool = False,
                 auto_fill: bool = True):
        self.executions = {}
        self.unfilled = unfilled
        self.fail_orders = fail_orders
        self.auto_fill = bool(auto_fill)
        self.open_orders: list[dict] = []
        self.positions: dict[str, float] = {}
        # 开仓均价。只记数量的话 dry-run 的持仓没有成本，浮盈永远算不出来，
        # 「跟单盈亏」页在模拟模式下就只能是空白。
        self.entry: dict[str, float] = {}
        self.last_price: dict[str, float] = {}
        self.calls: list[tuple] = []
        self._next_id = 1

    def snapshot(self) -> dict:
        """导出模拟账户的可持久化状态（持仓/均价/挂单/最近价/单号）。

        dry-run 的 broker 本来是纯内存，重启就没了 —— 但引擎的 filled 账本
        和 pending 挂单存在 state.db，重启会恢复。若 broker 持仓不同步恢复，
        账本说「已持有」而 broker 说「空仓」，撮合和对账全乱。所以每轮撮合
        后把这份状态一并写进 state.db，启动时再读回来。
        """
        return {
            "positions": dict(self.positions),
            "entry": dict(self.entry),
            "last_price": dict(self.last_price),
            "open_orders": [dict(o) for o in self.open_orders],
            "executions": dict(self.executions),
            "next_id": int(self._next_id),
        }

    def restore(self, state: dict | None) -> None:
        """从持久化状态恢复；坏数据一律忽略，宁可从空仓开始。"""
        if not isinstance(state, dict):
            return
        try:
            self.positions = {str(k): float(v)
                              for k, v in dict(state.get("positions") or {}).items()}
            self.entry = {str(k): float(v)
                          for k, v in dict(state.get("entry") or {}).items()}
            self.last_price = {str(k): float(v)
                               for k, v in dict(state.get("last_price") or {}).items()}
            self.open_orders = [dict(o) for o in (state.get("open_orders") or [])
                                if isinstance(o, dict)]
            self.executions = dict(state.get("executions") or {})
            self._next_id = max(1, int(state.get("next_id") or 1))
        except (TypeError, ValueError, AttributeError):
            # 数据损坏就保持空仓，绝不把异常状态带进交易逻辑。
            pass

    def _oid(self) -> int:
        value = self._next_id
        self._next_id += 1
        return value

    def get_symbol_precision(self, symbol):
        return 5, 3

    def format_quantity(self, symbol, quantity):
        return round(quantity, 3)

    def format_price(self, symbol, price):
        return round(price, 5)

    def set_leverage(self, symbol, leverage):
        self.calls.append(("set_leverage", symbol, leverage))
        return True
        return True

    def set_margin_mode(self, symbol, mode):
        self.calls.append(("set_margin_mode", symbol, mode))
        return True
        return True

    def _apply_fill(self, symbol: str, side: str, quantity: float,
                    price: float) -> None:
        """把一笔成交记进净持仓。

        累加而不是覆盖：真交易所是净持仓，覆盖会让「加仓只补差额」这类逻辑
        在自检里变成假的（have 永远是上一笔的量）。存带符号的净持仓
        （正=多、负=空），get_positions 再折成 side + 绝对值。
        """
        delta = quantity if side.upper() == "BUY" else -quantity
        prev = self.positions.get(symbol, 0.0)
        net = prev + delta
        if abs(net) < 1e-12:
            self.positions.pop(symbol, None)
            self.entry.pop(symbol, None)
            return
        same_side = abs(prev) < 1e-12 or (prev > 0) == (net > 0)
        old = self.entry.get(symbol, price)
        # 同向加仓按数量加权；反手（净持仓变号）以本次成交价为新成本
        self.entry[symbol] = (
            (abs(prev) * old + quantity * price) / (abs(prev) + quantity)
            if same_side else price)
        self.positions[symbol] = net

    def place_limit_order(self, symbol, side, quantity, price,
                          reduce_only=False, client_order_id=None):
        oid = self._oid()
        self.calls.append(("LIMIT", symbol, side, quantity, price))
        if self.fail_orders:
            return None
        if not self.unfilled and self.auto_fill:
            self.executions[str(oid)] = quantity
            self._apply_fill(symbol, side, quantity, price)
        else:
            self.open_orders.append({"order_id": oid, "symbol": symbol,
                                     "side": side, "type": "LIMIT",
                                     "price": price, "quantity": quantity,
                                     "client_order_id": client_order_id or ""})
        return {"order_id": oid, "symbol": symbol, "side": side,
                "quantity": quantity, "price": price, "status": "NEW",
                "client_order_id": client_order_id or ""}

    def match_orders(self, marks: dict) -> list[str]:
        """按标记价撮合挂着的限价单，返回本轮成交的品种。

        语义和真交易所一致：**买单要价格跌到限价才成交**（`mark <= 限价`），
        **卖单要价格涨到限价才成交**（`mark >= 限价`）。「更优价」挂单本来
        就是等价格回到更好的位置，价格没到就不该成交 —— 一挂就成交的模拟仓
        会让人以为这套逻辑稳赚。
        """
        if self.unfilled or self.auto_fill or not self.open_orders:
            return []
        marks = marks or {}
        for _s, _p in marks.items():
            try:
                if float(_p) > 0:
                    self.last_price[_s] = float(_p)
            except (TypeError, ValueError):
                pass
        filled: list[str] = []
        keep: list[dict] = []
        for o in self.open_orders:
            mark = float(marks.get(o["symbol"]) or 0.0)
            buy = str(o["side"]).upper() == "BUY"
            hit = mark > 0 and (mark <= o["price"] if buy else mark >= o["price"])
            if not hit:
                keep.append(o)
                continue
            self.executions[str(o["order_id"])] = o["quantity"]
            self._apply_fill(o["symbol"], o["side"], float(o["quantity"]),
                             float(o["price"]))
            self.calls.append(("FILL", o["symbol"], o["side"],
                               o["quantity"], o["price"]))
            filled.append(o["symbol"])
        self.open_orders = keep
        return filled

    def get_open_orders(self, symbol=None, strict=False):
        # 模拟盘查询永远成功，strict 与否都返回真实的 list（不会是 None）。
        return [o for o in self.open_orders
                if symbol is None or o["symbol"] == symbol]

    def cancel_all_orders(self, symbol):
        removed = [o for o in self.open_orders if o["symbol"] == symbol]
        self.open_orders = [o for o in self.open_orders if o["symbol"] != symbol]
        self.calls.append(("CANCEL_ALL", symbol, len(removed)))
        return True

    def cancel_order(self, symbol, order_id):
        if any(o["symbol"] == symbol and str(o["order_id"]) == str(order_id)
               for o in self.open_orders):
            # Never infer an unfilled cancellation from a user's existing position.
            self.executions.setdefault(str(order_id), 0.0)
        self.open_orders = [o for o in self.open_orders
                            if not (o["symbol"] == symbol
                                    and str(o["order_id"]) == str(order_id))]
        self.calls.append(("CANCEL", symbol, order_id))
        return True

    def get_positions(self):
        # unrealized_pnl 给 None 而不是 0：模拟仓不知道标记价，交回调用方
        # 按「标记价 - 开仓价」算；写 0 会被当成「真的不赚不亏」。
        return [{"symbol": s, "side": "LONG" if q > 0 else "SHORT",
                 "quantity": abs(q),
                 "entry_price": self.entry.get(s, 0.0),
                 "unrealized_pnl": None, "leverage": 20}
                for s, q in self.positions.items() if q]

    def place_market_order(self, symbol, side, quantity, reduce_only=False,
                           ref_price: float = 0.0):
        self.calls.append(("MARKET", symbol, side, quantity))
        # 市价单必定成交。dry-run 没有真实成交价，优先用最近标记价；
        # 标记价还没有时（刚启动/追单那一刻没撮合过）用调用方给的参考价
        # （追单传原挂单限价），绝不能「假成交」——那样账本加了、持仓却空，
        # 概览和成交表都看不到，用户以为程序没反应。
        price = float(self.last_price.get(symbol, 0.0) or 0.0)
        if price <= 0 and ref_price > 0:
            price = float(ref_price)
        if price <= 0 and reduce_only:
            price = float(self.entry.get(symbol, 0))
        if price <= 0:
            return None
        if reduce_only:
            held = self.positions.get(symbol, 0)
            if not held or (held > 0) == (side.upper() == "BUY"):
                return None
            quantity = min(quantity, abs(held))
        self._apply_fill(symbol, side, quantity, price)
        return {"order_id": self._oid(), "symbol": symbol,
                "quantity": quantity, "price": price, "status": "FILLED"}

    def close_position(self, symbol, quantity=None):
        have = self.positions.get(symbol, 0.0)
        qty = abs(have) if quantity is None else min(abs(have), float(quantity))
        left = abs(have) - qty
        if left > 1e-9:
            self.positions[symbol] = left if have > 0 else -left
        else:
            self.positions.pop(symbol, None)
            self.entry.pop(symbol, None)

        self.calls.append(("CLOSE", symbol, qty))
        return True
