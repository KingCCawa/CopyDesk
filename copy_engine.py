"""事件流跟单引擎：按成交事件的时间顺序处理，杜绝幽灵单。

为什么不用「持仓快照 diff」：
  快照只看净结果。若他在两次轮询之间开仓又止损平仓，快照里这个品种
  从没出现过，diff 不会产生任何平仓事件，我方挂着的入场限价单就不会被撤；
  等价格回落成交，就变成一笔他已经平掉、我却还开着的幽灵仓位。

本引擎的规则：
  1. 每条 OPEN 事件挂一笔入场限价单（更优价 / 容差价由开关决定），
     登记为 pending，不阻塞等待成交；
  2. 每条 CLOSE 事件**无条件撤掉该品种所有挂单**，
     不管我方有没有仓位、入场单有没有成交、入场价用的是哪种模式；
     有仓位才平仓；
  3. 按事件时间顺序处理，同一批里「开→平→再开」也能正确依次执行；
  4. 事件按 Fill.key 幂等去重（key = 秒/品种/方向/开平的事件桶标识），
     重复轮询、同一秒逐笔成交分两轮返回都不会重复开平；开仓键按时效淘汰，减仓键保留至更换带单员；
  5. pending 单每轮 reconcile：已成交/已消失则销账，超时则撤单。

  py -3.12 copy_engine.py --selftest   # 八个场景的回归验证
"""
from __future__ import annotations

import argparse
import json
import logging
import time
import uuid
from bisect import bisect_left
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from math import floor, isfinite
from decimal import Decimal
from typing import Any

from feed import Fill, Rule, entry_limit_price, EXAMPLE_PORTFOLIO_ID
from position_ledger import replay as replay_lead, wallet_state

# 入场单的 clientOrderId 前缀。重启对账只认这个标记，账户里手动挂的单不碰。
ORDER_TAG = "copy_"


@dataclass
class PendingOrder:
    symbol: str
    order_id: Any
    side: str
    qty: float
    limit: float
    leverage: int
    created_at: float
    source_key: str
    # 历史未平仓位的挂单不设 300s 超时：它等的是几小时前的开仓价，
    # 只有他平仓（CLOSE 无条件撤单）才该撤。
    historical: bool = False




from risk.limits import Limits
from core.review import ReviewBook
from core.entry_window import eligible_lots, fresh
from core.exit_basis import ExitBasis
from core.entry_basis import EntryBasis
from core.sizing import target_position, entry_step
from risk.capacity import entry_leverage, fit_entry
from core.orders import EntryJournal, OrderLifecycle
from simulation.broker import MemoryBroker


class CopyEngine(OrderLifecycle):
    def __init__(self, executor, rule: Rule, logger=None, store=None,
                 portfolio_id: str = ""):
        self.executor = executor
        self.rule = rule
        self.portfolio_id = str(portfolio_id or "")
        # 跟单起点：这个时刻之前的成交（含带单员原有仓位）永久不算信号。
        # 用持久化的时间锚点，而不是只靠 seen —— seen 有 TTL，淘汰后历史
        # 事件会重新变成「新信号」，换人后就会把他的存量仓位开进来。
        self.follow_start_wall = 0.0
        self.needs_baseline = False
        self._replay = None
        # 跟单前他就持有、且至今未平的仓位：按他的开仓价挂更优价限价单，
        # 只有价格回到那个位置或更优才成交，不追高；已平掉的不跟。
        self.follow_history_positions = True
        self.entry_permitted = lambda: True
        self._entry_deadline = None
        # key -> 首次见到的 monotonic 时刻；配合 _seen_order 做有界淘汰
        self.seen: dict[str, float] = {}
        self._close_keys: dict[tuple[str, str], list[str]] = {}
        self._incomplete_history: set[tuple[str, str]] = set()
        self._seen_order: deque[str] = deque()
        self.pending: dict[str, PendingOrder] = {}
        # 带单员等效仓位账本：(品种, 方向) -> 他还持有的数量。
        # 只统计本程序开始跟踪后的 OPEN/CLOSE（程序本来就不补开历史单）。
        # 用于把「他平掉多少比例」换算成我方该平多少，存进 state.db。
        self.ledger: dict[tuple[str, str], float] = {}
        # 「按事件累计已安排开仓量」。与真实持仓刻意分开：
        #   - 下单成功就计入（含未成交挂单），避免同一笔目标重复挂；
        #   - 带单员平仓时按比例缩减；
        #   - **用户手动平仓不动它** —— 这正是「我平掉的不再被补回来」的关键。
        # 目标累计 - 本表 = 还差多少要开。表里记的是「跟了多少」，
        # 不是「现在持多少」。
        self.filled: dict[tuple[str, str], float] = {}
        # 每个品种「上一次读到的持仓量」。只用来判断「持仓有没有减少」，
        # 从而区分「旧挂单没成交」和「用户手动平了仓」。不落库：重启后
        # 一律按 0 起算，宁可保守（不扣账本）也不重复开仓。
        self._pos_seen: dict[str, float] = {}
        # 撤单确认失败、但已经强行平仓的品种：入场单还挂在交易所上，
        # 每轮再试一次撤掉，成功就移除。
        self._cancel_retry: set[str] = set(json.loads(store.get("cancel_retry_v1", "[]"))) if store else set()
        # 逐仓保证金预算（USDT）。0 = 不限制。
        # 逐仓下「爆仓损失 ≈ 该仓位保证金」，所以「所有仓位保证金之和 ≤ 预算」
        # 就等价于「最坏情况亏损 ≤ 预算」。多交易员时每个引擎各有自己的预算，
        # 互不侵占 —— 这是「投给 A 的钱爆了不影响到 B」的实现点。
        self.margin_budget = 0.0
        # 爆仓保护：距爆仓小于这个百分比就**主动市价平掉本程序的份额**。
        # 为什么必须主动平：交易所逐仓强平是按**整个 symbol** 的仓位执行的，
        # 同一 symbol 上如果还有用户自己或别的交易员的仓，会被一起平掉。
        # 主动平能精确按账本量平，只撤自己那一份。0 = 关闭。
        self.liq_guard_pct = 10.0
        # 被爆仓保护平掉的 (品种, 方向)：在带单员该方向归零之前不再补回，
        # 否则下一轮 rebalance 会按目标重新开进去 —— 那是「平了又补」。
        self._liq_blocked: set[tuple[str, str]] = set()
        # 跟单开关（只监控 / 跟单）持久化。每次启动都从「只监控」开始，
        # 必须用户手动点「开始跟单」才下单；止损时也会自动关。存量 ON 状态
        # 在 _restore 里归零，避免重启后把不该开的仓位重新开回来。
        self.follow_enabled = False
        # 本轮实时标记价（品种 -> 价）。入场更高优价用：轮询到信号时若
        # 实时价已比带单员均价更优，挂单价跟随实时价而非死守固定偏移。
        # 每轮 process() 覆盖；缺省空 dict 时行为与旧版完全一致。
        self._live_marks: dict[str, float] = {}
        # 本交易员累计已实现亏损（正数=亏）。由界面每轮按 pnl 账本写入。
        # 预算 = 额度 − 已占保证金 − 已实现亏损：爆一次就少一份，
        # 否则「仓位消失、预算回满」会让 100 U 变成连亏 300。
        self.realized_loss = 0.0
        # 最近一次「切不到逐仓」的原因，界面读它做常驻告警。
        self.margin_blocked = ""
        # 换人后第一轮要清掉交易所上的旧挂单（见 rebuild_from_exchange）
        self._purge_orphans = False
        # 带单员钱包余额推算（不含未实现盈亏）：敞口比例的分母。
        # 用 marginBalance 直接做分母，他浮亏越深比例越大，等于被动加杠杆；
        # 这里存剥掉浮亏后的钱包余额，只在已实现盈亏和出入金时变化。
        self.lead_wallet = 0.0
        self.wallet_state = None
        self._wallet_anchored = False
        self.fund_changes: deque[dict] = deque(maxlen=100)
        # 已计入 wallet 归因的 CLOSE 事件 key，防 _unsee 重试重复累加
        self._pnl_counted: deque[str] = deque(maxlen=1000)
        # actions 是定长 deque，装满后 len() 恒等于 maxlen —— 用「开始前的
        # 长度」切片会永久返回空列表，动作流和账本就断供了。这里改用单调
        # 序号：每 append 一次 +1，取「序号大于起点」的那些。
        self.review = ReviewBook()
        self._action_seq = 0
        self.action_sink = None
        self.actions: deque[dict] = deque(maxlen=500)
        self.log = logger or logging.getLogger(__name__)
        self.store = store
        self.limits = Limits()
        self.journal = EntryJournal(store)
        self.exit_basis = ExitBasis(store, self.portfolio_id)
        self.entry_basis = EntryBasis(store, self.portfolio_id)
        self.risk_locked = bool(store and store.get("risk_locked") == "1")
        self.orders_ready = True
        self.resume_cutoff = 0.0
        if store is not None:
            self._restore()

    @staticmethod
    def _stamp(ts: str) -> float:
        """流水时间戳 -> 本地挂钟秒；解析失败返回 0（不做年龄过滤）。"""
        try:
            return datetime.strptime(ts[:19], "%Y-%m-%d %H:%M:%S").timestamp()
        except (ValueError, TypeError):
            return 0.0

    def _restore(self) -> None:
        """重启后恢复去重水位与在途挂单；换带单员时重置跟单起点。"""
        now_wall = time.time()
        mono = time.monotonic()
        saved_pid = str(self.store.get("lead_portfolio_id", "") or "")
        # 库里还是示例占位 ID / 空 = 从未真正跟过，不算「换人」。
        # 否则真实 ID 的持仓会被这个从没用过的默认值触发清空 —— 每次重启
        # 都判定换人，filled/sim_broker_json 归零，rebalance 重新挂单。
        uninitialized = (not saved_pid or saved_pid == EXAMPLE_PORTFOLIO_ID)
        changed = (bool(self.portfolio_id) and not uninitialized
                   and saved_pid != self.portfolio_id)
        if changed and (self.journal.active or self.journal.deferred or self.journal.protected):
            raise RuntimeError(f"原带单员 {saved_pid} 仍有待核实委托或平仓，请先恢复原配置")
        if changed:
            # 换人 / 首次跟这个人：他账上原有的仓位不是我们的开仓信号。
            self.store.clear_seen()
            self.journal.clear_manual()
            self.store.set("ledger_json", "")
            self.store.set("filled_json", "")
            # 旧目标的挂单不属于新目标：db 里清掉，并在下一轮把交易所上
            # 还挂着的同前缀单撤掉（见 rebuild_from_exchange）。
            self.store.clear_pending()
            self.pending.clear()
            self._purge_orphans = True
            self.store.set("last_run_wall", "0")
            self.store.set("follow_start_wall", "0")
            self.store.set("lead_portfolio_id", self.portfolio_id)
            self.needs_baseline = True
            self.log.info("跟单目标 %s -> %s：重置起点，历史仓位不跟",
                          saved_pid or "无", self.portfolio_id)
        else:
            self.follow_start_wall = float(
                self.store.get("follow_start_wall", 0) or 0)
            # 未初始化的占位 ID（空 / 示例默认值）纠正为本轮真实 ID，
            # 但不碰 filled / 持仓 —— 这些是真实数据，不是上一个交易员的。
            if self.portfolio_id and uninitialized:
                self.store.set("lead_portfolio_id", self.portfolio_id)
            self.needs_baseline = not bool(
                float(self.store.get("last_run_wall", 0) or 0))
        ttl = max(600.0, float(getattr(self.rule, "max_signal_age_s", 900)) * 2.0)
        self.store.prune_seen(now_wall - ttl)
        for k, wall in self.store.load_seen().items():
            self.seen[k] = mono - max(0.0, now_wall - float(wall))
            if "|CLOSE|" not in k:
                self._seen_order.append(k)
            else:
                self._note_close(k)
        for row in self.store.load_pending():
            age = max(0.0, now_wall - float(row["created_wall"]))
            self.pending[row["symbol"]] = PendingOrder(
                symbol=row["symbol"], order_id=row["order_id"],
                side=row["side"], qty=float(row["qty"]),
                limit=float(row["limit"]), leverage=int(row["leverage"]),
                created_at=mono - age, source_key=row["source_key"] or "",
                historical=bool(row.get("historical", 0)))
        self._load_ledger()
        self._load_filled()
        self.lead_wallet = float(self.store.get("lead_wallet", 0) or 0)
        last = float(self.store.get("last_run_wall", 0) or 0)
        # 补单窗口 = 信号有效期。last 只用来区分首次运行，不能当下界，
        # 否则上次运行同一秒内产生、还没来得及处理的事件会被误吞。
        max_age = float(getattr(self.rule, "max_signal_age_s", 900))
        self.resume_cutoff = now_wall - max_age if last else 0.0
        # 恢复止损锁。跟单开关统一从「只监控」起：无论库里存的是 0 还是 1，
        # 启动都不自动下单，必须用户手动点「开始跟单」；存量 ON 一并归零写盘，
        # 否则刚才关闭的开关会被旧值重新打开。
        if changed:
            self._liq_blocked.clear()
            self._save_liq_blocked()
        else:
            try:
                self._liq_blocked = {
                    tuple(k.split("|", 1))
                    for k in json.loads(
                        self.store.get("liq_blocked_json", "[]") or "[]")
                    if isinstance(k, str) and "|" in k}
            except (ValueError, TypeError, AttributeError):
                self._liq_blocked = set()
        self.follow_enabled = False
        if self.store:
            self.store.set("follow_enabled", "0")
        self.log.info("状态已恢复：seen=%d pending=%d ledger=%d last_run=%s "
                      "follow=%s liq_blocked=%d",
                      len(self.seen), len(self.pending), len(self.ledger),
                      f"{last:.0f}" if last else "首次运行",
                      "ON" if self.follow_enabled else "MONITOR-ONLY",
                      len(self._liq_blocked))

    def _load_ledger(self) -> None:
        raw = self.store.get("ledger_json", "") if self.store else ""
        if not raw:
            return
        try:
            for k, v in json.loads(raw).items():
                symbol, side = str(k).split("|", 1)
                self.ledger[(symbol, side)] = float(v)
        except (ValueError, TypeError, AttributeError):
            self.log.warning("仓位账本解析失败，本轮平仓退化为整仓平")

    def _load_filled(self) -> None:
        raw = self.store.get("filled_json", "") if self.store else ""
        if not raw:
            return
        try:
            for k, v in json.loads(raw).items():
                symbol, side = str(k).split("|", 1)
                self.filled[(symbol, side)] = float(v)
        except (ValueError, TypeError, AttributeError):
            self.log.warning("已跟开仓账本解析失败，按 0 起算")
            return
        # 打出来才好判断「重启后会不会重复开仓」：账本为空而带单员持仓还在，
        # 第一轮 rebalance 会按目标补开一次。
        if self.filled:
            self.log.info("已跟账本恢复 %d 个品种：%s", len(self.filled),
                          ", ".join(f"{k[0]} {k[1]} {v:g}"
                                    for k, v in list(self.filled.items())[:4]))

    def _set_filled(self, symbol: str, side: str, value: float) -> None:
        key = (symbol, side)
        v = max(0.0, float(value))
        if v <= 1e-12:
            self.filled.pop(key, None)
        else:
            self.filled[key] = v
        self._save_filled()

    def _save_filled(self) -> None:
        if self.store:
            self.store.set("filled_json", json.dumps(
                {f"{s}|{side}": round(v, 12)
                 for (s, side), v in self.filled.items() if abs(v) > 1e-12}))

    def filled_of(self, symbol: str, side: str) -> float:
        """对外只读：本程序按事件已经跟了多少（含未成交挂单）。"""
        return self._filled_of(symbol, side)

    def _filled_of(self, symbol: str, side: str) -> float:
        return max(0.0, float(self.filled.get((symbol, side), 0.0)))

    def _add_filled(self, symbol: str, side: str, delta: float) -> None:
        key = (symbol, side)
        v = max(0.0, self.filled.get(key, 0.0) + float(delta))
        if v <= 1e-12:
            self.filled.pop(key, None)
        else:
            self.filled[key] = v
        self._save_filled()

    def _save_ledger(self) -> None:
        if self.store:
            self.store.set("ledger_json", json.dumps(
                {f"{s}|{side}": v for (s, side), v in self.ledger.items()}))

    def _update_wallet(self, ws, realized_delta: float = 0.0) -> dict | None:
        """记录钱包估算值，不根据余额差推断交易或出入金。"""
        prev = self.lead_wallet
        prev_anchored = self._wallet_anchored
        self.wallet_state = ws
        self._wallet_anchored = ws.anchored
        if ws.wallet > 0:
            self.lead_wallet = ws.wallet
            if self.store:
                self.store.set("lead_wallet", f"{ws.wallet:.8f}")

        # 只在「上一轮和这一轮都是空仓」时比较。
        # 持仓期间 wallet 是推算值，而推算只覆盖我们看得见的仓位 ——
        # 带单本 trade-history 一次只返回最近一个仓位的成交，他实际同时持有
        # 九个品种时我们只算得到一个的浮盈，差额全被当成「出入金」，
        # 于是每次价格波动都凭空播一条「资金变动」。宁可漏报，不能误报。
        if not ws.anchored or not prev_anchored:
            return None
        if prev <= 0 or ws.wallet <= 0:
            return None
        delta = ws.wallet - prev - realized_delta
        if abs(delta) < max(50.0, prev * 0.001):
            return None
        # **不推断出入金。** 公开的带单本接口没有出入金流水，钱包余额变化的
        # 原因无法穷尽：手续费、资金费、我们没跟到的平仓、结算、以及
        # trade-history 只返回最近一个仓位的成交导致的计算缺口。
        # 把这些差额说成「保证金转入/转出」是编造 —— 用户核对余额历史
        # 会发现根本没有这回事。只记 debug，不进播报、不进动作流。
        self.log.debug("带单员钱包余额 %+.4f USDT（%.4f -> %.4f）；"
                       "原因未公开，不推断为出入金",
                       delta, prev, ws.wallet)
        return None

    def begin_following(self, portfolio_id: str) -> None:
        """运行中换带单员：重置起点、清账本与水位，首轮重新建立基线。"""
        if (self.journal.active or self.journal.deferred or self.journal.protected
                or self._cancel_retry or self.risk_locked):
            raise RuntimeError("风控锁定或仍有未核实订单")
        for symbol in list(self.pending):
            ok, msg = self.cancel_entry(symbol)
            if not ok:
                raise RuntimeError(msg)
        self.portfolio_id = str(portfolio_id)
        if self.store:
            self.store.set("exit_basis_v1", "{}")
        self.exit_basis = ExitBasis(self.store, self.portfolio_id)
        if self.store:
            self.store.set(self.entry_basis.KEY, "")
        self.entry_basis = EntryBasis(self.store, self.portfolio_id)
        self.follow_start_wall = 0.0      # 由基线轮按窗口内最新成交时间确定
        self.seen.clear()
        self.review.rows.clear()
        self._close_keys.clear()
        self._incomplete_history.clear()
        self._seen_order.clear()
        self.ledger.clear()
        self.filled.clear()
        self.journal.clear_manual()
        # 旧目标的挂单必须撤掉：historical 单永不超时，几小时后成交就是
        # 一笔账本为 0 的无人管理仓位。
        for _sym, _p in list(self.pending.items()):
            try:
                self._cancel_ours(_sym)
            except Exception as e:
                self.log.warning("换人时撤单失败 %s：%s", _sym, e)
        self.pending.clear()
        self.resume_cutoff = 0.0
        self.needs_baseline = True
        # 换人后旧的钱包余额和出入金记录都不属于新目标，一起清掉
        self.lead_wallet = 0.0
        self.wallet_state = None
        self._wallet_anchored = False
        self.fund_changes.clear()
        # 旧目标的止损锁属于另一个交易员，必须清掉并写盘；换人是全新开始，
        # 跟单开关也恢复为 ON（除非用户之后再次手动停）。
        self._liq_blocked.clear()
        self._save_liq_blocked()
        self.set_follow_enabled(True)
        if self.store:
            self.store.clear_seen()
            # 旧挂单已在上面向交易所撤掉、内存 pending 也清了，DB 里的
            # pending 行必须同步清掉：否则重启后 _restore 会把这些已撤销的
            # 挂单认回来，rebuild_from_exchange 跳过该品种，导致新目标建仓
            # 延迟甚至账本错乱。与 _restore 的换人分支保持一致。
            self.store.clear_pending()
            self.store.set("ledger_json", "")
            self.store.set("filled_json", "")
            self.store.set("lead_wallet", "0")
            self.store.set("last_run_wall", "0")
            self.store.set("follow_start_wall", "0")
            self.store.set("lead_portfolio_id", self.portfolio_id)
        self.log.info("切换跟单目标 %s：历史仓位不跟，下轮建立基线",
                      self.portfolio_id)

    def _note_close(self, key):
        symbol, side, _, _stamp = key.split("|", 3)
        keys = self._close_keys.setdefault((symbol, side), [])
        index = bisect_left(keys, key)
        if index == len(keys) or keys[index] != key:
            keys.insert(index, key)

    def _unique_history(self, fills):
        by_key = {f.key: f for f in fills}
        for key in self.journal.deferred:
            self._note_close(key)
        earliest = {}
        limit = self._entry_limit()
        now = time.time()
        for f in by_key.values():
            if f.action == "CLOSE":
                self._note_close(f.key)
            elif not limit or fresh(self._stamp(f.ts), now, limit):
                leg = f.symbol, f.side
                earliest[leg] = min(f.ts[:19], earliest.get(leg, f.ts[:19]))
        # A partial public response can omit a middle reduction but still
        # include a later one. Only inspect closes overlapping eligible entries.
        self._incomplete_history.clear()
        for leg, stamp in earliest.items():
            keys = self._close_keys.get(leg, ())
            start = bisect_left(keys, f"{leg[0]}|{leg[1]}|CLOSE|{stamp}")
            if any(keys[i] not in by_key for i in range(start, len(keys))):
                self._incomplete_history.add(leg)
        return list(by_key.values())

    def _exit_ratio(self, fill, replay):
        # The current page can omit the initial open or an earlier reduction.
        # Cached quantities affect the denominator only, never entry eligibility.
        before = self.exit_basis.before.get(fill.key, replay.close_before.get(fill.key, 0.0))
        return min(float(fill.qty) / before, 1.0) if before > 1e-9 else 1.0

    def drain(self, fills: list[Fill], *, queue_closes=False, monitoring=False) -> list[Fill]:
        ordered = sorted({f.key: f for f in fills}.values(), key=lambda f: (f.ts, f.action != "OPEN"))
        now = time.monotonic()
        # 运行中也要挡超龄 OPEN：接口偶发延迟时，一条几小时前的开仓会带着
        # 旧价格进窗口，拿去挂限价等于在完全错的位置接盘。CLOSE 不受此限，
        # 撤单/平仓是保护动作。0 = 关闭该检查（自检里用固定历史时间戳）。
        # Rule 的正式字段叫 max_signal_age_s（feed.py），早期这里误读成
        # signal_max_age_s 并在 GUI 里临时挂了个同名别名。非 GUI 路径
        # （main.py / 独立引擎）没有那个别名，会读到默认 0 而关掉超龄保护。
        # 现在优先读别名（保持现有覆盖/自检语义），缺省回落到正式字段 900。
        max_age = self._entry_limit()
        age_cutoff = time.time() - max_age if max_age > 0 else 0.0
        ttl = max(600.0, float(getattr(self.rule, "max_signal_age_s", 900)) * 2.0)
        expired = []
        while self._seen_order:
            _k = self._seen_order[0]
            _t = self.seen.get(_k)
            if _t is None:
                # _unsee 删过 seen 但 deque 里可能还留着陈旧条目。它的时间
                # 已不存在，直接弹出；否则下面 now-now=0 会让整个淘汰队列
                # 永久卡在队头，后面的过期条目再也清不掉（seen 无界增长）。
                self._seen_order.popleft()
                continue
            if now - _t > ttl:
                expired.append(self._seen_order.popleft())
            else:
                break
        for k in expired:
            self.seen.pop(k, None)
        if self.store and expired:
            self.store.drop_seen(expired)

        fresh, swallowed = [], []
        for f in ordered:
            stamp = self._stamp(f.ts)
            # 跟单起点之前的成交一律忽略：带单员原有的仓位、换人前的旧流水
            # 都不是新信号。这个判定不依赖 seen，TTL 淘汰后也不会复活。
            if (self.follow_start_wall and stamp
                    and stamp <= self.follow_start_wall):
                continue
            if f.key in self.seen:
                continue
            if (age_cutoff and stamp and stamp < age_cutoff
                    and f.action == "OPEN"):
                swallowed.append(f.key)
                self.seen[f.key] = now
                self._seen_order.append(f.key)
                self.review.note(f, "信号过期", monitoring=monitoring)
                # 必须留痕：静默吞掉信号的话，用户只会看到「他没跟单」，
                # 事后翻日志也查不出是取数晚了还是引擎判断不跟。
                self.log.warning(
                    "跳过超龄开仓信号 %s %s（%s，已过 %.0f 秒，"
                    "超过 %d 秒有效期），不拿旧价挂单",
                    f.symbol, f.side, f.ts, time.time() - stamp, max_age)
                continue
            if (self.resume_cutoff and stamp and stamp < self.resume_cutoff
                    and f.action == "OPEN"):
                # 过老的开仓信号只记水位、不补开，避免重启后补一堆历史单。
                # CLOSE 一律放行：撤单/平仓是保护动作。关掉程序期间带单员
                # 止损了，重启后若把这条也吞掉，我方就留下一笔无人管理的
                # 仓位或挂单。部分减仓不幂等，已处理的 CLOSE 键必须保留。
                swallowed.append(f.key)
                self.seen[f.key] = now
                self._seen_order.append(f.key)
                self.review.note(f, "超出恢复窗口", monitoring=monitoring)
                self.log.warning(
                    "重启补单窗口外的开仓信号 %s %s（%s），只记水位不补开",
                    f.symbol, f.side, f.ts)
                continue
            fresh.append(f)
        # Write the reduction before the dedup key. If we stop between these
        # writes the next poll merges both copies by key, never losing the exit.
        if queue_closes:
            for f in fresh:
                if f.action == "CLOSE":
                    self.journal.defer(f, self._exit_ratio(f, self._replay))
        for f in fresh:
            self.seen[f.key] = now
            if f.action != "CLOSE":
                self._seen_order.append(f.key)
        if self.store and (fresh or swallowed):
            self.store.mark_seen([f.key for f in fresh] + swallowed)
        return fresh

    def _unsee(self, key: str) -> None:
        """把下单失败的事件撤回 seen，下一轮重新尝试。"""
        self.seen.pop(key, None)
        # 同步摘掉淘汰队列里的条目。drain 的淘汰循环现在也能兜住漏网的
        # 陈旧 key，这里再主动清一次，避免队头长期挂一个无效条目空转。
        try:
            self._seen_order.remove(key)
        except (ValueError, AttributeError):
            pass
        if self.store:
            self.store.drop_seen([key])

    def _record(self, action: dict) -> dict:
        """写入动作流并盖单调序号。所有新增动作都必须走这里。"""
        self._action_seq += 1
        action["_no"] = self._action_seq
        self.actions.append(action)
        # All entry settlements, including cancels, are observed once at settlement.
        if action.get("type") != "ENTRY_SETTLED":
            self._observe_action(action)
        return action

    def _observe_action(self, action):
        if self.action_sink is not None:
            try:
                self.action_sink(action)
            except Exception:
                # Optional observers must never interrupt order handling.
                pass

    def _actions_since(self, start_no: int) -> list[dict]:
        """取本轮新增的动作，去掉内部序号后返回。"""
        return [{k: v for k, v in a.items() if k != "_no"}
                for a in self.actions if a.get("_no", 0) > start_no]

    @staticmethod
    def _sym_side(order_side: str) -> str:
        """挂单方向（BUY/SELL）→ 持仓方向（LONG/SHORT）。"""
        return "LONG" if str(order_side).upper() == "BUY" else "SHORT"

    def _entry_side(self, side: str) -> str:
        return "BUY" if side == "LONG" else "SELL"

    def _entry_limit(self) -> float:
        return float(getattr(self.rule, "signal_max_age_s",
                             getattr(self.rule, "max_signal_age_s", 900)) or 0)

    def _entry_groups(self, replay):
        after = 0.0 if self.follow_history_positions else self.follow_start_wall
        return eligible_lots(replay, self._stamp, time.time(), self._entry_limit(), after)

    def _may_enter(self):
        if self.wallet_state is not None and not (
                isfinite(self.wallet_state.wallet) and self.wallet_state.wallet > 0):
            return False
        deadline = self._entry_deadline
        if deadline is not None and (not isfinite(deadline) or time.monotonic() >= deadline):
            self.log.warning("本轮带单数据已过期，暂停新增委托并保留平仓处理")
            return False
        return self.entry_permitted()

    def _open(self, f: Fill, lead_notional: float | None = None,
              lead_avg_price: float | None = None,
              historical: bool = False, tag: str = "") -> bool:
        facts = dict(started=time.time(), requested_leverage=self.rule.leverage)
        reasons = []

        def note(status, pending=None):
            if not historical and not tag:
                self.review.note(f, status, pending, constraints=tuple(dict.fromkeys(reasons)), **facts)

        symbol = f.symbol
        if (symbol, f.side) in self._incomplete_history:
            note("历史不完整")
            return False
        age_limit = self._entry_limit()
        oldest = self._stamp(f.ts)
        group = self._replay.totals.get((symbol, f.side)) if self._replay else None
        if age_limit > 0:
            if not fresh(oldest, time.time(), age_limit):
                note("信号过期")
                return False
            if self._replay is not None:
                group = self._entry_groups(self._replay).get((symbol, f.side))
                if not group or (not historical and tag != "rebal" and f.key != group["last_key"]):
                    note("批次已合并或已平")
                    return False
                # A fresh small addition must not pull stale size back into the target.
                oldest = min(oldest, self._stamp(group["ts"]))
                lead_notional = group["notional"]
                lead_avg_price = lead_notional / group["qty"]
        blocked = ("入场暂停" if not self._may_enter() else
                   "风控锁定" if self.risk_locked else
                   "委托待核实" if not self.orders_ready or self.journal.active else
                   "撤单待核实" if symbol in self._cancel_retry else
                   "止损保护中" if symbol in self.protective_stops else
                   "平仓待处理" if self.journal.awaiting_close(symbol) else "")
        if blocked:
            reasons.append(blocked)
            self._unsee(f.key)
            note("保护或委托限制")
            return False
        # 无论旧挂单还在不在，都要读实际持仓再补差额：旧单可能已全部成交
        # （reconcile 清掉 pending）或部分成交，按全量重挂会重复开。
        have = 0.0
        positions: list = []
        try:
            positions = self.executor.binance.get_positions()
            have = next((abs(float(p.get("quantity", 0))) for p in positions
                         if p["symbol"] == symbol), 0.0)
        except Exception as e:
            self.log.error("%s 无法核实持仓，暂停开仓 %s", symbol, type(e).__name__)
            self._unsee(f.key)
            note("持仓待核实")
            return False
        if any(p["symbol"] == symbol and float(p.get("quantity", 0))
               and p.get("side") != f.side for p in positions):
            self.log.warning("%s 存在反向持仓，本轮不自动加仓", symbol)
            note("反向持仓")
            return False
        if symbol in self.pending:
            ok, msg = self.cancel_entry(symbol, cause="新信号撤旧单")
            if not ok:
                self.log.warning("%s", msg)
                self._unsee(f.key)
                note("撤单待核实")
                return False
            book = self._filled_of(symbol, f.side)
            try:
                positions = self.executor.binance.get_positions()
                have = next((abs(float(x["quantity"])) for x in positions
                             if x["symbol"] == symbol), 0.0)
            except Exception:
                self._unsee(f.key)
                note("持仓待核实")
                return False

        # lead_notional / lead_avg_price 由 process() 用增量账本传入：
        # 同品种多次开仓时是累计值，历史未平仓位是该批次的原始值。
        signal = lead_avg_price if lead_avg_price else f.price
        notional = lead_notional if lead_notional else f.notional
        tick = self.executor.price_step_of(symbol)

        # 等比：份额一律走 `target_position()`，和「仓位管理」页、
        # 成交事件表的「应开」同一个函数。这里原来自己按
        # `floor(my_notional / limit / step)` 算了一遍名义口径 —— 限价偏离
        # 他的均价的幅度会全部变成数量偏差，界面上显示的应开数量就不是
        # 实盘真正会下的数量，等于让排查页骗人。
        base = self.lead_wallet if self.lead_wallet > 0 else self.rule.lead_balance
        if group:
            base = group.get("entry_wallet", base)
        try:
            qty_step = entry_step(self.executor.binance, symbol)
        except Exception:
            self.log.warning("%s 数量步进未核实，本笔不开", symbol)
            note("精度待核实")
            return False
        lead_qty = (notional / signal) if signal > 0 else float(f.qty)
        live = float((getattr(self, "_live_marks", {}) or {}).get(symbol, 0.0) or 0.0)
        t = target_position(notional, lead_qty, f.side, base,
                            self.rule.my_equity, tick, qty_step, self.rule,
                            live_price=live)
        limit, target_qty, ratio = t["limit"], t["target_qty"], t["ratio"]
        # 差额按「事件累计已跟量」算，不看真实持仓：
        #   他开 100U 我跟了 X；我手动平掉 → 账本仍是 X，不会被补回来；
        #   他再开 100U → 目标 2X、账本 X，只补 X。
        # 真实持仓比账本多（用户手动加仓）时把差额并进账本，
        # 否则下一笔会按「目标 - 账本」再开一遍，等于重复。
        if (symbol, f.side) in self._liq_blocked:
            self.log.info("%s %s 已被爆仓保护平掉，等带单员归零后才重新跟",
                          symbol, f.side)
            note("保护锁定")
            return True
        book = self._filled_of(symbol, f.side)
        # **不把「账户持仓比账本多」并进账本**：那多出来的部分是用户自己
        # 开的仓（或别的策略），并进来程序就会以为已经跟满，后续事件少开
        # 甚至完全不开。账本只由「我方下单 / 成交 / 带单员平仓」驱动。
        have_side = next((str(p.get("side") or "").upper() for p in positions
                          if p["symbol"] == symbol), "")
        self._pos_seen[symbol] = have
        # 先按逐仓预算裁剪，再按交易所步进格式化：
        # 顺序反了的话，format_quantity 取整后的量可能又超出预算一点。
        # Binary subtraction can turn a 0.100 step-aligned gap into 0.099999…
        gap = max(0.0, float(Decimal(str(target_qty)) - Decimal(str(book))))
        facts.update(target=target_qty, booked=book, requested=gap, limit=limit)
        if not target_qty:
            reasons.append("目标数量为零")
        gap_qty = self._fit_to_budget(symbol, f.side, gap, limit, positions, reasons=reasons)
        qty = self.executor.binance.format_quantity(symbol, gap_qty)
        if qty < gap_qty:
            reasons.append("数量步进取整")
        if qty > gap_qty or not isfinite(qty):
            self.log.warning("%s 委托数量精度异常，本笔不开", symbol)
            note("精度待核实")
            return False
        if qty <= 0:
            if book >= target_qty and book > 0:
                self.log.info("%s 已按事件跟满 %.6f 张，不重复挂单",
                              symbol, book)
                note("目标已覆盖")
                return True
            self.log.warning("%s 计算数量 <= 0，跳过", symbol)
            note("低于限额或步进")
            return False

        if not self.verify_inventory(symbol, f.side, positions=positions):
            self._unsee(f.key)
            note("成交量待核实")
            return False
        try:
            leverage, change = entry_leverage(self, symbol, f.side, qty, limit, self.rule.leverage)
        except Exception:
            self.log.warning("%s 杠杆档位未核实或与现有持仓挂单冲突，本笔不开", symbol)
            note("无法确认杠杆")
            return False
        if leverage != self.rule.leverage:
            qty = self._fit_to_budget(symbol, f.side, qty, limit, leverage=leverage, reasons=reasons)
            if qty <= 0:
                note("低于限额或步进")
                return False
        try:
            lev_ok = not change or self.executor.binance.set_leverage(symbol, leverage)
        except Exception as e:
            lev_ok = False
            self.log.error("%s 设置 %dx 杠杆异常：%s", symbol, leverage, e)
        if not lev_ok:
            # 品种最大杠杆低于设定值（-4028）。杠杆不一致时「需要的保证金」
            # 会差几倍（设 50x 实际 20x → 保证金是估算的 2.5 倍），
            # 逐仓预算就失去意义。宁可不开这一单。
            self.log.error("%s 无法设置 %dx 杠杆（品种上限可能更低），"
                           "为防保证金估算失准，本笔不开", symbol, leverage)
            note("杠杆设置失败")
            return False
        # 切不到逐仓就不许开：全仓下开仓等于放弃「损失上限 = 投入额」，
        # 一个仓位爆掉会吃掉整个账户余额。宁可漏这一单。
        if not self.executor.binance.set_margin_mode(
                symbol, self.rule.margin_type):
            msg = (f"{symbol} 切不到逐仓（有持仓/挂单时交易所会拒 -4047），"
                   "为防爆仓波及全账户，本笔不开")
            self.log.error("%s。请先在交易所把该品种改为逐仓或清空后再跟。",
                           msg)
            self.margin_blocked = msg
            note("逐仓设置失败")
            return False
        # Recheck the available balance after any collateral change.
        if (have or not change) and not isinstance(self.executor.binance, MemoryBroker):
            qty = self._fit_to_budget(symbol, f.side, qty, limit, leverage=leverage, reasons=reasons)
            if qty <= 0:
                note("低于限额或步进")
                return False
        client_id = (ORDER_TAG + ("hist_" if historical else "")
                     + symbol.lower()[:8] + "_" + uuid.uuid4().hex[:10])
        if not self._may_enter():
            self._unsee(f.key)
            note("入场暂停")
            return False
        if age_limit > 0 and not fresh(oldest, time.time(), age_limit):
            self.log.warning("%s 开仓信号在提交前过期，跳过本次委托", symbol)
            note("信号过期")
            return False
        self.journal.begin(symbol, f.side, client_id, qty, book, limit, historical, leverage=leverage)
        facts.update(sent=time.time(), client_id=client_id, quantity=qty, leverage=leverage)
        try:
            order = self.executor.binance.place_limit_order(
                symbol, self._entry_side(f.side), qty, limit,
                client_order_id=client_id)
        except Exception as e:
            # 异常冒泡会打断整批事件，而这一批已经标了 seen ——
            # 同批的 CLOSE 会一起丢掉，变成裸仓。这里必须自己接住。
            order = None
            self.log.error("%s 下单异常：%s", symbol, e)
        facts["returned"] = time.time()
        if not order:
            code = (getattr(self.executor.binance, "last_error", None) or {}).get("code")
            if type(code) is int:
                facts["error_code"] = code
            if code in (-1013, -1111, -1121, -2019, -4014, -4164):
                self.journal.finish(symbol)
                self.orders_ready = False
                self.log.error("%s 交易所拒单 %s，本轮停止新增委托", symbol, code)
            elif getattr(self.executor.binance, "fail_orders", False):
                self.journal.finish(symbol)
                self._unsee(f.key)
            else:
                self.log.error("%s 订单回执未知，冻结新增委托直到核实 %s", symbol, client_id)
            note("回执待核实" if symbol in self.journal.active else "提交失败")
            return False

        mode = self.executor.price_mode_text()
        self._add_filled(symbol, f.side, qty)
        self.pending[symbol] = PendingOrder(
            symbol=symbol, order_id=order.get("order_id"),
            side=self._entry_side(f.side), qty=qty, limit=limit,
            leverage=leverage, created_at=time.monotonic(),
            source_key=(tag + ":" if tag else
                        "hist:" if historical else "") + f.key,
            historical=historical)
        if self.store:
            self.store.upsert_pending(self.pending[symbol])
        self.journal.finish(symbol)
        self._record({"type": "ENTRY", "symbol": symbol,
                             "source_key": self.pending[symbol].source_key,
                             "side": f.side, "qty": qty, "limit": limit,
                             "signal": signal, "leverage": leverage,
                             "copy_multiplier": self.rule.copy_multiplier, "target_qty": target_qty,
                             "price_mode": mode, "historical": historical,
                             "lead_notional": round(notional, 2),
                             "notional_ratio": round(ratio, 6)})
        # 与 ACTION 行重复，只在 DEBUG 留底；界面看 ACTION 就够了
        self.log.debug("开仓跟随 %s %s qty=%s limit=%s (基准 %s, 名义 %.2f, %s%s)",
                      symbol, f.side, qty, limit, signal, notional, mode,
                      "，历史未平仓位" if historical else "")
        note("已提交", self.pending[symbol])
        return True

    def margin_used(self, positions: list | None = None,
                    strict: bool = False) -> float:
        """本交易员当前占用的逐仓保证金（估算）。

        只算**账本里那部分**（`min(账户持仓, 账本)`）：账户里用户自己开的
        仓不该算进这个交易员的预算。

        `strict=True` 时读不到持仓会抛异常（`_fit_to_budget` 用）：
        读不到就当 0 等于给出「无限额度」，一轮故障就能开出 N 倍的仓。
        """
        if positions is None:
            if strict:
                positions = self.executor.binance.get_positions()
            else:
                try:
                    positions = self.executor.binance.get_positions()
                except Exception:
                    return 0.0
        lev = max(1, int(self.rule.leverage or 1))
        total = 0.0
        # 未成交的挂单也要占额度：限价单在成交前**不出现在持仓里**，
        # 不把它算进去的话，同一轮几个 OPEN 会各自按满预算开 —— 带单员
        # 一次开多个品种是常态，这一条不修，预算就是 N 倍。
        held = {str(p.get("symbol") or "") for p in (positions or [])
                if abs(float(p.get("quantity") or 0)) > 0}
        for po in self.pending.values():
            # 该品种已经有持仓说明这单（或它的一部分）已经成交，
            # 再按挂单加一遍就是重复计费，会把预算算小、白白少开。
            if str(getattr(po, "symbol", "")) in held:
                continue
            px = float(getattr(po, "limit", 0) or 0)
            q = float(getattr(po, "qty", 0) or 0)
            if px > 0 and q > 0:
                total += q * px / lev
        for p in positions or []:
            q = abs(float(p.get("quantity") or 0))
            sym = str(p.get("symbol") or "")
            side = str(p.get("side") or "").upper()
            if q <= 0 or not sym:
                continue
            managed = min(q, self.managed_book(sym, side))
            if managed <= 0:
                continue
            lev = max(1, int(p.get("leverage") or self.rule.leverage or 1))
            # 交易所给的逐仓保证金最准（它不随标记价缩水，开仓时锁定）。
            # 但它是「整个 symbol」的，含用户自己加的仓，所以要按
            # 「托管量 / 账户持仓」分摊，不能整笔算进来。
            iso = float(p.get("margin") or 0)
            if iso > 0 and q > 0:
                total += iso * (managed / q)
                continue
            px = float(p.get("mark_price") or p.get("entry_price") or 0)
            if px <= 0:
                continue
            total += managed * px / lev
        return total

    def _fit_to_budget(self, symbol: str, side: str, qty: float,
                       price: float, positions: list | None = None, *, market=False, leverage=None, reasons=None) -> float:
        """Check new entries only. Never cap a risk-reducing exit."""
        if qty <= 0:
            return 0.0
        try:
            if positions is None:
                positions = self.executor.binance.get_positions()
            return fit_entry(self, symbol, qty, price, positions, market=market, leverage=leverage,
                             reasons=reasons)
        except Exception as exc:
            if reasons is not None:
                reasons.append("保证金或规则待核实")
            self.log.error("%s 无法核实保证金或交易规则，本笔不开 (%s)", symbol, type(exc).__name__)
            return 0.0

    def loss_used(self, positions: list | None = None) -> float:
        """本交易员累计亏损（已实现 + 浮动，只算托管份额）。

        全仓下账户保证金共享，所以「占用多少保证金」不能代表风险；
        真正要盯的是「已经亏了多少」。浮亏按 `托管量 / 账户持仓` 分摊，
        用户自己那部分盈亏不算进来。
        """
        realized = max(0.0, float(getattr(self, "realized_loss", 0.0) or 0.0))
        if positions is None:
            try:
                positions = self.executor.binance.get_positions()
            except Exception:
                return realized
        unreal = 0.0
        for p in positions or []:
            acct = abs(float(p.get("quantity") or 0))
            if acct <= 0:
                continue
            symbol = str(p.get("symbol") or "")
            side = str(p.get("side") or "").upper()
            book = min(acct, self.managed_book(symbol, side))
            if book <= 0:
                continue
            u = float(p.get("unrealized_pnl") or 0)
            unreal += u * (book / acct)
        return realized + max(0.0, -unreal)

    def guard_loss(self, positions: list | None = None) -> list[str]:
        """全仓下的份额隔离：累计亏损达到份额就把本交易员的仓位全部退出。

        全仓强平是按**整个账户**算的，一个仓位亏光会吃掉全部余额（包括别的
        交易员的份额）。交易所不提供按份额隔离的机制，只能在亏损达到自己的
        份额之前主动退出。

        `liq_guard_pct` 在全仓下表示「亏到份额的百分之多少就止损」（默认 90）。
        这能挡住正常行情与常规插针；**挡不住跳空穿仓** —— 那是全仓的固有代价。
        """
        budget = float(getattr(self, "margin_budget", 0.0) or 0.0)
        pct = float(getattr(self, "liq_guard_pct", 0.0) or 0.0)
        if budget <= 0 or pct <= 0:
            return []
        if positions is None:
            try:
                positions = self.executor.binance.get_positions()
            except Exception as e:
                self.log.warning("亏损止损：读持仓失败，本轮跳过：%s", e)
                return []
        self.observe_inventory(positions)
        used = self.loss_used(positions)
        if used < budget * pct / 100.0:
            return []
        self.lock_risk()
        killed: list[str] = []
        for p in positions or []:
            symbol = str(p.get("symbol") or "")
            side = str(p.get("side") or "").upper()
            if not symbol or side not in ("LONG", "SHORT"):
                continue
            acct = abs(float(p.get("quantity") or 0))
            book = self.managed_book(symbol, side)
            managed = min(acct, book)
            if managed <= 0:
                continue
            qty = self.guard_exit(symbol, side, positions)
            if not qty:
                continue
            self._record({"type": "LIQ_GUARD", "symbol": symbol, "side": side,
                          "qty": qty, "close_ratio": qty / managed,
                          "unmanaged_qty": max(0.0, acct - managed),
                          "our_position": True})
            killed.append(symbol)
        if killed:
            self.log.warning(
                "亏损止损：本交易员累计亏损 %.2f U，已达份额 %.2f U 的 %.0f%%，"
                "已执行减仓 %s，请核对余仓。该方向在带单员归零前不再开",
                used, budget, pct, ",".join(killed))
        return killed

    def guard_threshold(self) -> float:
        """实际生效的爆仓保护阈值（%）。

        配置值是**上限**，再被杠杆压一道：20x 下开仓瞬间距爆仓就只有
        1/20 = 4.6%，阈值要是 10% 就等于「一开仓立刻平掉」。所以取
        「开仓距离的一半」作硬上限 —— 20x → 2.5%，5x → 9.8%。
        """
        base = float(getattr(self, "liq_guard_pct", 0.0) or 0.0)
        if base <= 0:
            return 0.0
        lev = max(1, int(self.rule.leverage or 1))
        return min(base, (100.0 / lev) * 0.5)

    def guard_liquidation(self, positions: list | None = None,
                          marks: dict | None = None) -> list[str]:
        """距爆仓太近时主动市价平掉本程序的份额，返回被平掉的品种。

        这是「A 的交易员爆仓，只平 A 的份额，B 的保留」的实现点：
        不等交易所强平（它按 symbol 整体平），而是提前按**账本量**退出。
        账户里用户自己或其他来源的仓位不动 —— 平的是 `min(账本, 账户持仓)`。
        """
        pct = self.guard_threshold()
        if pct <= 0:
            return []
        if positions is None:
            try:
                positions = self.executor.binance.get_positions()
            except Exception as e:
                self.log.warning("爆仓保护：读持仓失败，本轮跳过：%s", e)
                return []
        self.observe_inventory(positions)
        marks = marks or {}
        killed: list[str] = []
        for p in positions or []:
            symbol = str(p.get("symbol") or "")
            side = str(p.get("side") or "").upper()
            if not symbol or side not in ("LONG", "SHORT"):
                continue
            acct = abs(float(p.get("quantity") or 0))
            book = self.managed_book(symbol, side)
            managed = min(acct, book)
            if managed <= 0:
                continue
            entry = abs(float(p.get("entry_price") or 0))
            # 必须有**真实标记价**才判断。拿开仓价兜底的话「距离」恒等于
            # 1/杠杆（20x 就是 4.6%），任何阈值都会立刻全平 —— 那是灾难。
            mark = (abs(float(marks.get(symbol) or 0))
                    or abs(float(p.get("mark_price") or 0)))
            if mark <= 0:
                continue
            liq = abs(float(p.get("liq_price") or 0))
            if liq <= 0:
                from pnl_tracker import liq_price
                liq = liq_price(entry, side,
                                int(p.get("leverage") or self.rule.leverage or 1))
            if liq <= 0 or mark <= 0:
                continue
            dist = ((liq - mark) / mark * 100.0 if side == "SHORT"
                    else (mark - liq) / mark * 100.0)
            if dist > pct:
                continue
            # 只平托管的那一份，用户的仓位留着
            self.lock_risk()
            # lock_risk cancels entries. Re-read the settled book before sizing an exit.
            managed = min(acct, self.managed_book(symbol, side))
            qty = self.guard_exit(symbol, side, positions)
            if not qty:
                continue
            self._record({"type": "LIQ_GUARD", "symbol": symbol, "side": side,
                          "qty": qty, "close_ratio": qty / managed,
                          "unmanaged_qty": max(0.0, acct - managed),
                          "our_position": True})
            self.log.warning(
                "%s %s 距爆仓只剩 %.2f%%（爆仓价 %.8g / 标记价 %.8g），"
                "已主动平掉托管份额 %.6g 张；该方向在带单员归零前不再补",
                symbol, side, dist, liq, mark, qty)
            killed.append(symbol)
        return killed

    def _release_liq_blocked(self) -> None:
        """带单员把该方向平到 0 之后，解除爆仓保护锁，允许重新跟随。"""
        if not self._liq_blocked or self._replay is None:
            return
        alive = set(self._replay.totals.keys())
        changed = False
        for k in list(self._liq_blocked):
            if k not in alive:
                self._liq_blocked.discard(k)
                changed = True
                self.log.info("%s %s 带单员已归零，解除爆仓保护锁",
                              k[0], k[1])
        if changed:
            self._save_liq_blocked()

    def _save_liq_blocked(self) -> None:
        """把当前止损锁写盘，重启后不再补回被止损平掉的方向。"""
        if self.store:
            self.store.set("liq_blocked_json", json.dumps(
                ["|".join(k) for k in sorted(self._liq_blocked)]))

    def lock_risk(self):
        self.risk_locked = True
        if self.store:
            self.store.set("risk_locked", "1")
        self.set_follow_enabled(False)
        self.cancel_risk_orders()

    def cancel_risk_orders(self):
        for symbol in list(self.pending):
            ok, msg = self.cancel_entry(symbol, cause="风控撤单")
            if not ok:
                self.log.error("风控撤单待重试 %s", msg)

    def set_follow_enabled(self, on: bool) -> None:
        """GUI 跟单开关的持久化入口（与按钮状态同源）。"""
        self.follow_enabled = bool(on)
        if self.store:
            self.store.set("follow_enabled", "1" if on else "0")

    def resume_follow(self) -> None:
        """手动恢复跟单：清掉止损锁，让 rebalance 按当前账本重新补差。

        用户主动承担风险重新跟，不再等带单员归零自动解锁。
        """
        if (self.journal.active or self._cancel_retry or (self.risk_locked and self.pending)
                or any(row["kind"] == "guard" for row in self.journal.residuals.values())):
            raise RuntimeError("仍有待核实的订单，暂时不能恢复")
        self.risk_locked = False
        if self.store:
            self.store.set("risk_locked", "0")
        if self._liq_blocked:
            self.log.info("手动恢复跟单，清除 %d 个止损锁", len(self._liq_blocked))
            self._liq_blocked.clear()
            self._save_liq_blocked()
        self.set_follow_enabled(True)

    def _cancel_ours(self, symbol: str) -> bool:
        """只撤**本程序挂的**单（clientOrderId 带 ORDER_TAG 前缀）。

        不能直接 `cancel_all_orders(symbol)`：那会把用户自己在同一品种上
        挂的委托一起撤掉。这和「不碰用户自己的仓位」是同一个原则 ——
        程序只管理自己下的单，账户里其余东西一律当别人的。

        返回 True 表示「我们的单已经全部不在挂单簿上」（本来就没有也算）。
        """
        base = self.executor.binance
        try:
            orders = base.get_open_orders(symbol, strict=True)
            if orders is None:
                return False
        except Exception as e:
            self.log.warning("%s 查询挂单失败，撤单结果未知：%s", symbol, e)
            return False
        ours = [o for o in (orders or [])
                if str(o.get("client_order_id") or "").startswith(ORDER_TAG)]
        if not ours:
            return True
        ok = True
        for o in ours:
            try:
                if not base.cancel_order(symbol, o.get("order_id")):
                    ok = False
            except Exception as e:
                self.log.warning("%s 撤单失败 %s：%s",
                                 symbol, o.get("order_id"), e)
                ok = False
        return ok

    def _close(self, f: Fill, ratio: float = 1.0,
               reason: str = "带单员平仓") -> bool:
        # 关键：无条件撤单。入场限价单常常还没成交对方就已止损，
        # 不撤掉它，价格回落时会自动成交成一笔无人管理的幽灵仓位。
        # 与入场价用更优价还是容差价完全无关，这一行两种模式都必须执行。
        symbol = f.symbol
        # 撤单失败必须让事件回到队列：否则 CLOSE 已进 seen、下轮不再处理，
        # 交易所却还挂着入场单，价格回落就成交成无人管理的幽灵仓位。
        try:
            cancelled = self._cancel_ours(symbol)
        except Exception as e:
            cancelled = False
            self.log.error("%s 撤单异常：%s", symbol, e)
        if not cancelled:
            self.log.error("%s 撤单未确认，保留待核实的入场单", symbol)
            self._cancel_retry.add(symbol)
            if self.store:
                self.store.set("cancel_retry_v1", json.dumps(sorted(self._cancel_retry)))
        had_pending = symbol in self.pending
        if (symbol in self.journal.active or symbol in self.journal.residuals or (had_pending and
                (not cancelled or self.settle_entry(self.pending[symbol], cause="平仓前撤单") is None))):
            # A reserved entry quantity is not proof of a filled position. Wait for
            # the exchange, even when there is an unrelated manual holding.
            self.journal.defer(f, ratio)
            self.log.warning("%s 原订单未确认，保留平仓事件", symbol)
            return False
        ratio = min(1.0, max(0.0, float(ratio)))

        # 平仓量按**本程序账本**算，不按账户持仓 —— 这是「不追踪用户自己
        # 开的仓」的核心：账户里可能还有用户手动开的同品种仓位，按账户
        # 持仓平会把人家的仓一起平掉。账本只记「我方按事件该持多少」。
        book_before = self._filled_of(symbol, f.side)
        # 账本为 0 = 本程序没跟过这个方向。此时账户里的仓是**用户自己开的**，
        # 一律不动。宁可留下孤儿仓（记 WARN 让人处置），也不能把用户的仓平掉。
        try:
            positions = self.executor.binance.get_positions()
        except Exception as e:
            # get_positions 失败不能当成「无仓位」，否则只撤单不平仓
            self.journal.defer(f, ratio)
            self._unsee(f.key)
            self.log.error("%s 读取持仓失败，平仓事件保留，下轮重试：%s",
                           symbol, e)
            return False
        matching = [p for p in positions if p["symbol"] == symbol]
        if len(matching) > 1 or (matching and matching[0].get("side") not in ("LONG", "SHORT")):
            self.journal.defer(f, ratio)
            self.log.error("%s 持仓方向无法唯一确定，暂缓平仓", symbol)
            return False
        acct_qty, acct_side = next(
            ((abs(float(p.get("quantity", 0))), str(p.get("side") or "").upper())
             for p in positions if p["symbol"] == symbol), (0.0, ""))
        # 能平的上限 = min(账本, 账户同向持仓)。方向不符就不动手：
        # 账户是空头而账本记多头时平仓会变成反向开仓。
        if not self.verify_inventory(symbol, f.side, positions=positions):
            self.journal.defer(f, ratio)
            return False
        managed = 0.0
        if not self.stop_outstanding(symbol):
            self.cap_managed(symbol, f.side, acct_qty if acct_side == f.side else 0.0)
        if (book_before > 0 and acct_qty > 0
                and (not acct_side or acct_side == f.side)):
            managed = min(self.managed_book(symbol, f.side), acct_qty)
        _, qp = self.executor.binance.get_symbol_precision(symbol)
        step = 10.0 ** (-qp)
        target = managed
        skip_tiny = False
        if managed > 0 and ratio < 1.0 - 1e-9:
            target = floor(managed * ratio / step) * step
            if target <= 0:
                # 带单员这一笔减仓量不足一个最小步进：不能按整块平掉——
                # 他只减 0.1% 而我方全平，是严重的敞口错配。跳过本次平仓，
                # 且账本也不动（下面 skip_tiny 分支），等累计减仓够一步再平。
                skip_tiny = True
                self.log.info(
                    "%s 减仓比例 %.3f%% 不足最小步进(%.6g)，本轮不平仓、"
                    "仅撤单；账本保持不变", symbol, ratio * 100, step)
        has_position = target > 0 and not skip_tiny
        if has_position:
            executed = self.submit_exit(symbol, f.side, target, "follow", f.key, ratio,
                                        account_qty=acct_qty)
            if not executed:
                if (symbol not in self.journal.active and symbol not in self.journal.residuals
                        and self.managed_book(symbol, f.side) > 0):
                    self.journal.defer(f, ratio)
                return False
            target = executed
        else:
            self.journal.discard_deferred(f.key)
            if book_before > 0 and not skip_tiny:
                # The user may already have manually reduced this position.
                manual = book_before - self.managed_book(symbol, f.side)
                self._add_filled(symbol, f.side, -book_before * ratio)
                if manual:
                    self.journal.set_manual(symbol, f.side, manual * (1 - ratio))
        self._record({"type": "CLOSE_FOLLOW", "symbol": symbol, "source_key": f.key,
                             "side": f.side,
                             "cancelled_pending": had_pending,
                             "our_position": has_position,
                             "cancel_only": not has_position,
                             "close_ratio": round(ratio, 6),
                             "close_qty": (target if has_position else 0.0),
                             # 账户里还有多少不属于本程序管理的仓位：
                             # 用户自己开的同品种仓位，我们不动它。
                             "unmanaged_qty": max(0.0, acct_qty - managed)})
        if has_position:
            self.log.debug("平仓跟随 %s：比例=%.2f%%，平仓量=%s，"
                           "未成交入场单=%s",
                          symbol, ratio * 100,
                          target,
                          had_pending)
        else:
            self.log.debug("仅撤单 %s：本程序无仓位，带单员平仓未产生平仓动作"
                           "（已撤挂单=%s）", symbol, "是" if had_pending else "否")
        return has_position and symbol not in self.journal.residuals

    def _lots_after_start(self, symbol: str, side: str) -> bool:
        """该品种是否有「跟单起点之后」开的存活批次。"""
        rep = self._replay
        if rep is None or not self.follow_start_wall:
            return False
        for lot in rep.surviving:
            if (lot.symbol == symbol and lot.side == side
                    and self._stamp(lot.ts) > self.follow_start_wall):
                return True
        return False

    def rebalance(self) -> int:
        """按账本把我方仓位补到目标 —— 只补不减。

        为什么需要它：引擎只在「新 OPEN 事件」时下单。一条事件如果被漏掉
        （下单被拒、短时断线、数据源截断），账本是对的但仓位永久偏小，
        而且不会有任何后续事件来纠正。这里每轮拿账本目标和我方真实持仓比一次，
        只补有效期内仍存活的开仓批次。

        三条防线：
        - 该品种已有挂单就跳过，不重复下单；
        - 差额名义不到 max(5 USDT, 目标×5%) 就不动，避免 wallet 推算抖动
          引起反复调仓；
        - 我方方向和他相反时不自动反手，只记一条警告 —— 反手是另一套决策。
        """
        if not getattr(self.rule, "rebalance", True):
            return 0
        base = self.lead_wallet if self.lead_wallet > 0 else self.rule.lead_balance
        if base <= 0 or self.rule.my_equity <= 0 or self._replay is None:
            return 0
        try:
            positions = self.executor.binance.get_positions()
        except Exception as e:
            self.log.warning("对账补差：读取持仓失败，本轮跳过：%s", e)
            return 0
        held_sides = {}
        for p in positions:
            if abs(float(p.get("quantity", 0))) > 0:
                held_sides.setdefault(p["symbol"], set()).add(p["side"])
        now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        done = 0
        targets = (self._entry_groups(self._replay) if self._entry_limit() > 0
                   else self._replay.totals)
        for (symbol, side), t in targets.items():
            qty = float(t.get("qty") or 0.0)
            notional = float(t.get("notional") or 0.0)
            if qty <= 0 or notional <= 0 or symbol in self.pending:
                continue
            other_sides = held_sides.get(symbol, set()) - {side}
            if (symbol, side) in self._liq_blocked:
                continue
            book = self._filled_of(symbol, side)
            # 同样不把账户多余持仓并进账本（见 _open 注释）：
            # 那是用户自己的仓位，不是「本程序已经跟过的量」。
            # 存量仓位（开仓在跟单起点之前、至今未平）：只要 follow_history_positions
            # 开着（默认开，语义就是「镜像他未平的历史仓位」），就必须在这里
            # 补开。以前这里无条件 continue，导致基线轮之后才出现的存量仓位
            # （或基线轮那轮没跟到的）永远没人补 ——「他没平掉的已有仓位不开」。
            # 只有明确关掉历史仓跟随，才把起点前的批次当历史跳过。
            if (book <= 0 and not self._lots_after_start(symbol, side)
                    and not self.follow_history_positions):
                continue
            if other_sides:
                self.log.warning("对账补差：%s 本程序为 %s、带单员为 %s，"
                                 "不自动反手",
                                 symbol, "/".join(sorted(other_sides)), side)
                continue
            avg = notional / qty
            try:
                tick = self.executor.price_step_of(symbol)
                step = entry_step(self.executor.binance, symbol)
            except Exception:
                continue
            if tick <= 0 or step <= 0:
                continue
            t = target_position(notional, qty, side, t.get("entry_wallet", base),
                                self.rule.my_equity, tick, step, self.rule)
            limit = t["limit"]
            target_notional = t["target_notional"]
            target_qty = t["target_qty"]
            # 补差按「目标 - 已跟账本」：手动平掉的仓位账本没减，
            # 所以这里 gap 为 0，不会把用户平掉的仓偷偷补回来。
            gap = float(Decimal(str(target_qty)) - Decimal(str(book)))
            if gap <= 0:
                continue
            if gap * limit < max(5.0, target_notional * 0.05):
                continue
            synth = Fill(ts=t.get("ts", now_ts), action="OPEN", side=side, symbol=symbol,
                         price=avg, qty=qty, notional=notional)
            self.log.info("对账补差 %s %s：目标 %s 张，已跟 %s 张，补 %s 张",
                          symbol, side, target_qty, book, gap)
            if self._open(synth, lead_notional=notional, lead_avg_price=avg,
                          tag="rebal"):
                done += 1
        return done

    # ---------- 手动干预（界面按钮调用） ----------
    def cancel_entry(self, symbol: str, *, cause="委托已撤销") -> tuple[bool, str]:
        """撤销某品种的入场挂单。

        改「更优幅度」不会影响已经挂出去的限价单 —— 交易所不会替你改价，
        必须撤了重挂。所以界面要能直接撤。

        账本处理：撤单等于「这笔没成交」，把这部分从已跟账本里扣回来，
        再用真实持仓抬一次底（可能已部分成交）。不扣的话账本永远偏高，
        后续他加仓会少开且没有事件能纠正。
        """
        p = self.pending.get(symbol)
        if p is None:
            return False, f"{symbol} 没有挂着的入场单"
        try:
            ok = self._cancel_ours(symbol)
        except Exception as e:
            return False, f"{symbol} 撤单异常：{type(e).__name__}: {e}"
        if not ok:
            return False, f"{symbol} 撤单未被交易所确认"
        if self.settle_entry(p, cause=cause) is None:
            return False, f"{symbol} 撤单成交量未确认"
        side = self._sym_side(p.side)
        # 不再用「账户持仓」抬底：账户里可能是用户自己开的同品种仓位，
        # 抬上去会让程序误判已经持有，后续事件不再开。
        self._record({"type": "ENTRY_CANCELLED", "symbol": symbol,
                      "side": side, "qty": float(p.qty)})
        self.log.info("%s 手动撤销入场挂单 %s 张", symbol, p.qty)
        return True, f"{symbol} 已撤销 {p.qty:g} 张的入场挂单"

    def chase_entry(self, symbol: str) -> tuple[bool, str]:
        """撤掉限价单，**按市价**把这一笔追进去。

        用途：「更优价」挂单等的是价格回落，但行情一路走掉时这单就废了。
        追单等于承认「不等了，按现在的价开」，数量和原挂单一致。

        账本处理与 `_open` 的撤旧重挂一致：撤单先扣回，市价成交后再加回，
        所以追完账本仍然等于「按事件应持」，不会被下一轮 rebalance 再补一次。
        """
        if self.rule.leverage > self.limits.leverage:
            return False, "超过杠杆上限"
        if (self.risk_locked or self.journal.active or not self.orders_ready
                or self.journal.awaiting_close(symbol) or symbol in self.protective_stops
                or symbol in self._cancel_retry):
            return False, "风控锁定或委托未核实"
        p = self.pending.get(symbol)
        if p is None:
            return False, f"{symbol} 没有挂着的入场单"
        base = self.executor.binance
        try:
            ok = self._cancel_ours(symbol)
        except Exception as e:
            return False, f"{symbol} 撤单异常：{type(e).__name__}: {e}"
        if not ok:
            return False, f"{symbol} 撤单未确认，不追单（避免两张单叠加）"
        remaining = self.settle_entry(p, cause="追单前撤单")
        if remaining is None or remaining <= 0:
            return False, "没有已确认可追的剩余数量"
        side = self._sym_side(p.side)
        # 追单也是开仓：逐仓必须在位、预算必须够。原来看都不看，等于给
        # 「预算已用尽」留了一个后门 —— 点一下追单就能超配。
        try:
            leverage, change = entry_leverage(self, symbol, side, remaining, p.limit,
                                              min(self.rule.leverage, p.leverage))
        except Exception:
            return False, "无法确认杠杆"
        if not base.set_margin_mode(symbol, self.rule.margin_type):
            return False, (f"{symbol} 无法切到逐仓（可能有挂单），"
                           "为防爆仓波及全账户，不追单")
        try:
            if change and not base.set_leverage(symbol, leverage):
                return False, "杠杆设置失败"
        except Exception:
            return False, "无法确认杠杆"
        fit = self._fit_to_budget(symbol, side, remaining,
                                  float(p.limit or 0), market=True, leverage=leverage)
        formatted = base.format_quantity(symbol, fit)
        if formatted > fit or not isfinite(formatted):
            return False, "追单数量精度异常"
        fit = formatted
        if fit <= 0:

            return False, f"{symbol} 逐仓预算不足，追单会超配，已取消"
        if not self.verify_inventory(symbol, side):
            return False, "账户成交未核实，已停止追单"
        options = {}
        if hasattr(base, "query_order"):
            cid = ORDER_TAG + "chase_" + uuid.uuid4().hex[:16]
            self.journal.begin(symbol, side, cid, fit, self._filled_of(symbol, side), p.limit, False,
                               leverage=leverage)
            options["client_order_id"] = cid
        try:
            order = base.place_market_order(symbol, p.side, fit,
                                            ref_price=float(p.limit or 0), **options)
        except Exception as exc:
            return False, f"{symbol} 追单结果未知 {type(exc).__name__}"
        if not order or order.get("status") != "FILLED":
            return False, f"{symbol} 市价追单未确认"
        fit = float(order["quantity"])
        self.remember_entry(symbol, side, order.get("order_id"), fit, self.managed_book(symbol, side))
        self._add_filled(symbol, side, fit)
        self.journal.finish(symbol)
        self._record({"type": "ENTRY_CHASE", "symbol": symbol, "side": side,
                      "qty": fit, "limit": float(p.limit),
                      "signal": 0.0, "leverage": leverage,
                      "price_mode": "市价追单"})
        self.log.info("%s 市价追单 %s 张（原限价 %.8g）",
                      symbol, fit, p.limit)
        return True, f"{symbol} 已市价追单 {fit:g} 张"

    def close_manual(self, symbol: str, ratio: float = 1.0,
                     qty: float | None = None,
                     allow_unmanaged: bool = False, *,
                     expected_side: str | None = None) -> tuple[bool, str]:
        """手动平仓。`qty` 优先；否则按 `ratio` 平持仓的比例。

        `allow_unmanaged` 在用户明确确认后为 True：账本没记录但账户里
        确实有的仓也平。单笔平仓和一键全平都传它；一键全平由 GUI 先弹
        说明范围的确认框，确认后才逐个品种调用。

        **刻意不缩「已跟账本」**：用户自己平掉的部分不该被 `rebalance()`
        补回来，这正是「按事件跟单」的核心 —— 他下一笔新开仓照常按那一笔
        的份额跟，但已经平掉的老仓位不再追。
        """
        if symbol in self.journal.active or self.journal.awaiting_close(symbol):
            return False, f"{symbol} 仍有待核实的委托，请先检查风控中心"
        base = self.executor.binance
        if symbol in self.pending:
            ok, reason = self.cancel_entry(symbol)
            if not ok:
                return False, reason
        elif not self._cancel_ours(symbol):
            return False, f"{symbol} 入场委托状态未确认"
        try:
            positions = base.get_positions()
        except Exception as e:
            return False, f"读持仓失败：{type(e).__name__}: {e}"
        if sum(p["symbol"] == symbol for p in positions) > 1:
            return False, f"{symbol} 双向持仓，请在交易所核对方向"
        row = next((x for x in positions if x["symbol"] == symbol), None)
        acct = abs(float((row or {}).get("quantity", 0) or 0))
        if acct <= 0:
            return False, f"{symbol} 当前没有持仓"
        side = str(row.get("side") or "").upper()
        if side not in ("LONG", "SHORT"):
            return False, f"{symbol} 持仓方向未确认"
        if expected_side is not None and side != expected_side:
            return False, f"{symbol} 持仓方向已变化，请刷新后重新确认"
        book = self.managed_book(symbol, side)
        managed = book > 0.0
        # 默认只平「本程序管理的那部分」。传 allow_unmanaged 才放行账本外
        # 的仓位；GUI 在单笔/全平前都会弹确认说明范围。
        if not managed:
            if not allow_unmanaged:
                return False, (f"{symbol} 账户里有 {acct:g} 张，但本程序没跟过"
                               "这个方向，不动它（那是你自己开的仓）")
            book = acct
            self.log.info("%s 账本无记录，按用户确认强制平仓 %.6g 张",
                          symbol, acct)
        have = min(book, acct)
        step = 10.0 ** (-base.get_symbol_precision(symbol)[1])
        target = have if qty is None else min(have, abs(float(qty)))
        if qty is None and ratio < 1.0 - 1e-9:
            target = floor(have * max(0.0, ratio) / step) * step
        if target <= 0:
            return False, "平仓数量不足最小步进"
        executed = self.submit_exit(symbol, side, target, "manual", account_qty=acct)
        if not executed:
            return False, f"{symbol} 平仓未确认成交，请核对订单状态"
        target = executed
        whole = target >= acct - step / 2.0
        self._record({"type": "MANUAL_CLOSE", "symbol": symbol, "side": side,
                      "qty": target,
                      "close_ratio": (1.0 if whole else round(target / have, 6)),
                      "unmanaged_qty": max(0.0, acct - (have if managed else target)),
                      "our_position": managed})
        self.log.info("%s 手动平仓 %s 张（占持仓 %.1f%%）",
                      symbol, "全部" if whole else f"{target:g}",
                      100.0 if whole else target / have * 100.0)
        if symbol in self.journal.residuals:
            return False, f"{symbol} 仅成交 {target:g} 张，请到风控中心处理余量"
        extra = f"（账户另留 {acct - have:g} 张非本程序仓位）" \
            if managed and acct - have > 1e-9 else ""
        who = "本程序" if managed else "手动仓"
        return True, (f"{symbol} 已平掉{who}全部 {target:g} 张{extra}" if whole
                      else f"{symbol} 已平掉{who} {target:g}/{have:g} 张{extra}")

    def _drain_cancel_retry(self) -> None:
        """把「平仓时没撤掉」的入场单补撤掉，并同步本地挂单表。

        补撤成功后必须同时把 `pending` 和 `state.db` 里的那条删掉 ——
        只删交易所不删本地，下一轮 `reconcile` 会以为单子还在、或者
        `rebuild_from_exchange` 把它又认回来。
        """
        for sym in list(self._cancel_retry):
            if not self._cancel_ours(sym):
                continue
            if sym in self.pending and self.settle_entry(self.pending[sym]) is None:
                continue
            self._cancel_retry.discard(sym)
            if self.store:
                self.store.set("cancel_retry_v1", json.dumps(sorted(self._cancel_retry)))
            self.log.info("%s 之前没撤掉的入场单已补撤", sym)

    def rebuild_from_exchange(self) -> bool:
        """把交易所里本程序挂的单反向登记进 pending（每轮 process 都跑）。

        state.db 丢了、换机器、或者上次退出时没来得及写库，本地 pending 会是空的，
        但交易所那笔限价单还挂着。不认回来就没人管它：超时撤单不会触发，
        带单员平仓时虽然 _close() 会无条件撤单兜底，但在这之前它一直敞着。

        只接管 clientOrderId 带 ORDER_TAG 前缀的单，账户里手动挂的单一律不动。
        重建的单 created_at 从现在算起（交易所不返回挂单创建时间），
        所以超时撤单会晚一个 fill_timeout_s，这是可接受的代价。
        """
        try:
            opens = self.executor.binance.get_open_orders(strict=True)
        except Exception as e:
            # 每轮都会重试，别把日志刷爆：只报第一次和状态翻转。
            if not getattr(self, "_reconcile_warned", False):
                self.log.warning("挂单对账失败，后续自动重试：%s", e)
                self._reconcile_warned = True
            return False
        self._reconcile_warned = False
        if not isinstance(opens, list):
            return False
        if getattr(self, "_purge_orphans", False):
            # 刚换过带单员：上一任留下的挂单还在交易所上，全部撤掉且不认回。
            # 不撤的话，historical 单永不超时，几小时后成交就是一笔
            # 账本为 0 的无人管理仓位。
            self._purge_orphans = False
            killed = 0
            for o in opens:
                if not str(o.get("client_order_id") or "").startswith(ORDER_TAG):
                    continue
                try:
                    self._cancel_ours(o.get("symbol"))
                    killed += 1
                except Exception as e:
                    self.log.warning("清理旧目标挂单失败 %s：%s",
                                     o.get("symbol"), e)
            if killed:
                self.log.info("换人清理：撤销上一任遗留挂单 %d 笔", killed)
            return True
        now = time.monotonic()
        adopted = []
        for o in opens:
            cid = str(o.get("client_order_id") or "")
            if not cid.startswith(ORDER_TAG):
                continue
            symbol = o.get("symbol")
            if not symbol or symbol in self.pending or symbol in self.journal.active:
                continue
            hist = cid.startswith(ORDER_TAG + "hist_")
            p = PendingOrder(
                symbol=symbol, order_id=o.get("order_id"),
                side=str(o.get("side") or ""),
                qty=float(o.get("quantity") or 0),
                limit=float(o.get("price") or 0),
                leverage=self.rule.leverage, created_at=now,
                source_key="hist:rebuilt" if hist else "",
                historical=hist)
            self.pending[symbol] = p
            # 认回的挂单也要进账本：只建 pending 不记 filled 的话，
            # 这张单成交后 rebalance 会按「目标 − 账本」再开一遍，
            # 变成双倍持仓（账本为 0，所以这笔多出来的永远不会被平）。
            side_k = self._sym_side(p.side)
            if self._filled_of(symbol, side_k) < p.qty:
                self._set_filled(symbol, side_k, p.qty)
            if self.store:
                self.store.upsert_pending(p)
            adopted.append(symbol)
        if adopted:
            self._record({"type": "RECONCILE_ADOPT",
                                 "symbols": adopted})
            self.log.info("挂单对账：接管 %d 笔本程序遗留挂单 %s",
                          len(adopted), ",".join(adopted))
        return True

    def reconcile(self) -> None:
        now = time.monotonic()
        timeout = float(getattr(self.rule, "entry_timeout_s", 300))
        for symbol, p in list(self.pending.items()):
            try:
                # strict=True：查询失败返回 None，绝不当成「单已消失」。
                # 网络抖动/限流时交易所单还挂着，误判会把它销账、永久丢失。
                opens = self.executor.binance.get_open_orders(symbol,
                                                              strict=True)
            except Exception:
                continue
            if opens is None:
                self.log.warning("%s 挂单查询失败，本轮不结算（单子保持挂起）",
                                 symbol)
                continue
            # 库里 order_id 存 TEXT、交易所返回 int，必须统一成 str 比较，
            # 否则每轮都误判「单已不在」并反复刷新计时。
            still_open = any(str(o.get("order_id")) == str(p.order_id)
                             for o in opens)
            if not still_open:
                remaining = self.settle_entry(p)
                if remaining is None:
                    continue
                self._record({"type": "ENTRY_SETTLED", "symbol": symbol,
                              "filled": remaining < p.qty, "executed": p.qty - remaining,
                              "remaining": remaining})
                continue
            if p.historical:
                # 历史未平仓位等的是几小时前的开仓价，不能按 300s 超时撤；
                # 他平仓时 CLOSE 会无条件撤单。
                continue
            if timeout > 0 and now - p.created_at > timeout:
                # 必须先确认撤单成功再销账 + 扣回账本。撤单被拒/网络抖动时
                # 单子还挂在交易所，若照样 pop + _add_filled(-qty)，就会留下
                # 一笔账本为 0 的幽灵单，成交后无人管理。失败就保留 pending，
                # 下一轮 process 会再次走到这里重试撤单。
                try:
                    ok = bool(self.executor.binance.cancel_order(
                        symbol, p.order_id))
                except Exception as e:
                    ok = False
                    self.log.warning("%s 超时撤单异常，下轮重试：%s", symbol, e)
                if not ok:
                    self.log.warning(
                        "%s 超时撤单未被确认，保留挂单，下一轮重试", symbol)
                    continue
                remaining = self.settle_entry(p, cause="入场超时撤单")
                if remaining is None:
                    continue
                self._record({"type": "ENTRY_TIMEOUT", "symbol": symbol,
                              "executed": p.qty - remaining, "remaining": remaining})
                # 更优价挂单本来就可能挂不上（价格没回到更优的位置）。
                # 说清后果：这条信号已经标记已见，不会重试，这一单就是漏了；
                # 但他下次加仓时会按累计名义补差额，所以不是永久错位。
                self.log.warning(
                    "%s 入场单超时已撤，已成交 %.8g，撤销 %.8g",
                    symbol, p.qty - remaining, remaining)

    def _historical_groups(self, rep) -> dict:
        """把重放后仍存活的历史批次按 (品种,方向) 汇总成可跟的一笔。"""
        if self._entry_limit() > 0:
            return self._entry_groups(rep)
        groups: dict[tuple[str, str], dict] = {}
        if not self.follow_start_wall:
            # 没有跟单锚点（自检、首次启动）就不存在「历史仓位」这个概念，
            # 否则会把窗口里所有存活批次都当成历史，导致开仓量翻倍。
            return groups
        for lot in rep.surviving:
            if self._stamp(lot.ts) > self.follow_start_wall:
                continue
            key = (lot.symbol, lot.side)
            g = groups.setdefault(key, {"qty": 0.0, "notional": 0.0,
                                        "ts": lot.ts})
            frac = lot.left / lot.qty if lot.qty else 0.0
            g["qty"] += lot.left
            g["notional"] += lot.notional * frac
        return groups

    def process(self, fills: list[Fill], lead_balance: float | None = None,
                marks: dict | None = None, follow: bool = True, *,
                entry_deadline: float | None = None) -> dict:
        """处理一批带单员成交。

        follow=False 时只做「监控」：仍重放、维护账本/钱包/基线、产出 signals
        供界面播报交易员操作，但不执行任何开平仓、止损、对账补单。用于
        「只看不做」模式（轮询照常，跟单关闭）。
        """
        start_no = self._action_seq
        self._entry_deadline = entry_deadline
        self._live_marks = dict(marks or {})
        # 每轮对账，不只首轮：既覆盖重启恢复，也兜住「下单请求超时、交易所
        # 其实已经挂上，但本地没登记」的孤儿单。下单 POST 故意不重试，
        # 靠带 copy_ 前缀的 clientOrderId 在这里认回来。
        # 补撤必须在认回之前：上一轮没撤掉的入场单如果先被
        # rebuild_from_exchange 认回来，接着又被撤掉，pending 和交易所
        # 就会一直对不上（每轮认回一次、撤一次）。
        self._drain_cancel_retry()
        if self.journal.active or self.journal.residuals:
            try:
                self.read_inventory()
            except (ConnectionError, TimeoutError, ValueError):
                self.log.warning("持仓未确认，旧余量已暂停自动补平")
        self.recover_entries()
        self.orders_ready = self.rebuild_from_exchange()
        if self.protective_stops:
            self.sync_stops()
        if self.journal.residuals and self.orders_ready:
            self.repair_exits(follow)
        if follow and self.rule.margin_type.upper() == "CROSSED" and self.margin_budget > 0:
            self.guard_loss()
        if self.risk_locked:
            self.cancel_risk_orders()
        fills = self._unique_history(fills)
        self.exit_basis.observe(fills)
        rep = replay_lead(fills)
        self._replay = rep
        # 账本每轮由全量重放覆盖，不再靠增量累加（那样会漏历史仓、被加仓打乱）

        # 敞口比例的分母用「钱包余额」而不是 marginBalance：后者含未实现
        # 盈亏，他浮亏越深分母越小，同一笔开仓算出的比例越大，跟单人会在
        # 最不该加仓的位置被动加杠杆。空仓时两者相等，是每次的校准点。
        balance = (float(lead_balance) if lead_balance is not None
                   else float(self.rule.lead_balance or 0.0))
        observed = wallet_state(rep, balance, marks or {})
        self.entry_basis.bind(rep, observed.wallet, self.lead_wallet, self.ledger)
        self.ledger = {k: t["qty"] for k, t in rep.totals.items()}
        self._save_ledger()
        self._update_wallet(observed, 0.0)

        if self.needs_baseline:
            self.needs_baseline = False
            stamps = [self._stamp(f.ts) for f in fills]
            stamps = [s for s in stamps if s > 0]
            self.follow_start_wall = max(stamps) if stamps else time.time()
            now = time.monotonic()
            keys = [f.key for f in fills]
            for k in keys:
                self.seen[k] = now
                if "|CLOSE|" not in k:
                    self._seen_order.append(k)
            if self.store:
                self.store.set("follow_start_wall", str(self.follow_start_wall))
                self.store.set("last_run_wall", time.time())
                if keys:
                    self.store.mark_seen(keys)
            # 历史未平仓位：按他的原始开仓价挂更优价限价单。限价单天然只在
            # 价格回到该位置或更优时成交，不会追高；已平批次已被核销，不跟。
            # 「只监控」(follow=False) 时只建立水位/去重基线，绝不挂历史单。
            opened = 0
            if follow and self.follow_history_positions:
                for (symbol, side), g in self._historical_groups(rep).items():
                    avg = g["notional"] / g["qty"] if g["qty"] else 0.0
                    if avg <= 0:
                        continue
                    synth = Fill(ts=g["ts"], action="OPEN", side=side,
                                 symbol=symbol, price=avg, qty=g["qty"],
                                 notional=g["notional"])
                    if self._open(synth, lead_notional=g["notional"],
                                  lead_avg_price=avg, historical=True):
                        opened += 1
            if follow:
                self.rebalance()
            return {"events": 0, "opened": opened, "closed": 0,
                    "cancel_only": 0, "skipped": 0,
                    "pending": len(self.pending),
                    "actions": self._actions_since(start_no),
                    "signals": [],       # 基线轮不播报历史事件
                    "baseline": True, "baseline_count": len(fills)}

        # With fresh-lot sizing, OPEN already uses final surviving quantities.
        # Queue reductions before entries but leave UI signals chronological.
        events = self.drain(fills, queue_closes=follow and self._entry_limit() > 0, monitoring=not follow)
        # 已知平仓盈亏仅用于余额差额诊断，不能据此确认资金划转。按 key 去重，
        # _unsee 重试的同一笔 CLOSE 不会重复计入。
        realized = 0.0
        for f in events:
            if (f.action == "CLOSE" and f.realized_pnl is not None
                    and f.key not in self._pnl_counted):
                realized += float(f.realized_pnl)
                self._pnl_counted.append(f.key)
        if realized:
            self._update_wallet(wallet_state(rep, balance, marks or {}),
                                realized)
        self.reconcile()
        if not follow:
            for event in events:
                if event.action == "OPEN":
                    self.review.note(event, "仅监控", monitoring=True)
        opened = closed = cancel_only = skipped = 0
        # follow=False（只监控）时跳过整个执行层：不开平仓、不止损、不对账
        # 补单。但上面的 drain/replay/账本/钱包/基线照常做，下面的 signals
        # 照常产出——界面据此播报交易员在做什么，只是我方不动手。
        if follow:
            deferred = self.journal.deferred.copy()
            retries = [Fill(**row["fill"]) for row in deferred.values()]
            # A failed read may have explicitly released this key. Restore it
            # before retrying, even if the source window no longer includes it.
            missing = [key for key in deferred if key not in self.seen]
            if missing:
                if self.store:
                    self.store.mark_seen(missing)
                self.seen.update(dict.fromkeys(missing, time.monotonic()))
            for f in retries + [event for event in events if event.key not in deferred]:
                if f.action == "OPEN":
                    # 累计量来自全量重放里「这笔 OPEN 发生当时」的持仓快照，
                    # 跨轮加仓也准，不依赖本轮 seen 里剩了几个事件。
                    # open_context 由全量重放得出，本身已含历史未平批次，
                    # 不能再叠加一次历史名义，否则会把已挂过的仓重复开。
                    ctx = rep.open_context.get(f.key, {})
                    notional = ctx.get("notional", f.notional)
                    avg = ctx.get("avg", f.price)
                    if self._open(f, lead_notional=notional,
                                  lead_avg_price=avg):
                        opened += 1
                    else:
                        skipped += 1
                else:
                    # 平仓比例来自全量重放：这笔 CLOSE 发生前他还持有多少。
                    ratio = (deferred[f.key]["ratio"] if f.key in deferred
                             else self._exit_ratio(f, rep))
                    if self._close(f, ratio=ratio):
                        closed += 1
                    elif (f.key in self.journal.deferred or f.symbol in self.journal.active
                          or f.symbol in self.journal.residuals):
                        skipped += 1
                    else:
                        cancel_only += 1
            # 爆仓保护要在 rebalance 之前：先把危险的仓位撤出来，
            # 再用对账补差决定还要不要开新仓（被锁的方向不会补）。
            self._release_liq_blocked()
            try:
                if str(getattr(self.rule, "margin_type", "")).upper() == "ISOLATED":
                    # 逐仓：按「距强平多远」退出，损失以该仓位保证金为限。
                    self.guard_liquidation(marks=marks)
                else:
                    # 全仓：按「已亏多少个份额」退出，靠主动止损模拟份额隔离。
                    self.guard_loss()
            except Exception as e:
                self.log.error("亏损/爆仓保护执行失败：%s", e)
        if self.store:
            self.store.set("last_run_wall", time.time())
        if follow:
            self.rebalance()
        signals = [{"key": f.key, "ts": f.ts, "action": f.action, "side": f.side,
                    "symbol": f.symbol, "price": round(f.price, 8),
                    "qty": f.qty, "notional": round(f.notional, 2),
                    "realized_pnl": f.realized_pnl}
                   for f in events]
        return {"events": len(events), "opened": opened, "closed": closed,
                "remaining_exits": len(self.journal.residuals),
                "cancel_only": cancel_only, "skipped": skipped,
                "pending": len(self.pending),
                "actions": self._actions_since(start_no),
                "signals": signals}

    def state(self) -> dict:
        ws = self.wallet_state
        return {"pending": [
            {"symbol": p.symbol, "side": p.side, "qty": p.qty,
             "limit": p.limit, "leverage": p.leverage,
             "age_s": round(time.monotonic() - p.created_at, 1)}
            for p in self.pending.values()],
            "seen_events": len(self.seen),
            "lead_wallet": self.lead_wallet,
            "wallet": ({"margin_balance": ws.margin_balance,
                        "unrealized": ws.unrealized,
                        "wallet": ws.wallet,
                        "anchored": ws.anchored,
                        "missing": list(ws.missing),
                        "lots": list(ws.lots)} if ws else None),
            "fund_changes": list(self.fund_changes)}




def _fill(action: str, ts: str, price: float = 68000.0,
          qty: float = 1.5, symbol: str = "BTCUSDT", side: str = "LONG") -> Fill:
    return Fill(ts=ts, action=action, side=side, symbol=symbol,
                price=price, qty=qty, notional=price * qty)


def _make(unfilled: bool, better_price_enabled: bool = True,
          slippage_tol_pct: float = 0.003, store=None,
          fail_orders: bool = False, portfolio_id: str = "",
          broker=None):
    from better_executor import BetterPriceExecutor
    if broker is None:
        broker = MemoryBroker(unfilled=unfilled, fail_orders=fail_orders)
    executor = BetterPriceExecutor(
        broker, None, None, dry_run=False, improve_pct=0.003,
        slippage_tol_pct=slippage_tol_pct,
        better_price_enabled=better_price_enabled,
        fill_timeout_s=300, poll_sec=1, tp_roe_pct=None, sl_roe_pct=None)
    rule = Rule(lead_balance=300000.0, my_equity=10000.0,
                leverage=20, improve_pct=0.003,
                slippage_tol_pct=slippage_tol_pct,
                better_price_enabled=better_price_enabled)
    # 自检用固定历史时间戳，默认关闭运行时年龄检查；场景 R 会显式打开。
    rule.signal_max_age_s = 0
    # 对账补差默认关：现有场景都在数「下了几笔单」，开着会被补差单干扰。
    # 场景 U 单独打开它验证行为。
    rule.rebalance = False
    return CopyEngine(executor, rule, store=store,
                      portfolio_id=portfolio_id), broker


def selftest():
    from tests.engine_regression import selftest as run
    return run()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    return selftest() if args.selftest else 0


if __name__ == "__main__":
    raise SystemExit(main())
