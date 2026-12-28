from __future__ import annotations

from copy_engine import MemoryBroker
from copy_engine import target_position
from pnl_tracker import snapshot as pnl_snapshot
from pnl_tracker import trades_from_actions
from risk.limits import Limits
from math import isfinite
from core.sizing import basis_of, entry_step, parse_multiplier
from core.reconciliation import capture_positions
import json
import time


class ExecutionMixin:
    def _restore_sim_broker(self) -> None:
        """重启/切回模拟盘时，从 state.db 恢复模拟仓的持仓与挂单。"""
        if self.store is None or not isinstance(self.broker, MemoryBroker):
            return
        try:
            raw = self.store.get("sim_broker_json", "") or ""
            state = json.loads(raw) if raw else None
        except (ValueError, TypeError):
            state = None
        self.broker.restore(state)

    def _save_sim_broker(self) -> None:
        """把模拟仓的持仓/挂单写盘；每轮撮合后调用，重启才能接着跟。"""
        if self.store is None or not isinstance(self.broker, MemoryBroker):
            return
        try:
            self.store.set("sim_broker_json",
                           json.dumps(self.broker.snapshot()))
        except (TypeError, ValueError):
            pass

    def sim_state(self) -> dict:
        """模拟账户的三个数：本金、历史段累计、本期已实现。

        为什么要分段：用户改「模拟资金」等于换一个本金重新跟，但之前赚的
        不能凭空消失。改本金时把「本期已实现」累进 `carried`，并把已实现
        打一个快照（`epoch`），之后的 `since = realized - epoch` 才算本期。
        """
        principal, carried, epoch, realized = 1000.0, 0.0, 0.0, 0.0
        if self.store is not None:
            try:
                if not self.store.get("sim_principal", ""):
                    # 首次启用模拟账户：把此刻定为新基准，并给曲线打一个
                    # 「从这以后才算」的水位 —— 旧快照是按 10000 记的，
                    # 和新的本金口径混在一条线上毫无意义。
                    self.store.set("sim_principal",
                                   float(self.cfg.get("sim_equity") or 1000.0))
                    self.store.set("sim_epoch_realized",
                                   float(self.store.pnl_realized("dry-run")))
                    self.store.set("sim_carried", 0.0)
                    self.store.set("sim_rebased_at", time.time())
                principal = float(self.store.get("sim_principal", 0) or 0) \
                    or float(self.cfg.get("sim_equity") or 1000.0)
                carried = float(self.store.get("sim_carried", 0) or 0)
                epoch = float(self.store.get("sim_epoch_realized", 0) or 0)
                realized = float(self.store.pnl_realized("dry-run"))
            except Exception:
                pass
        else:
            principal = float(self.cfg.get("sim_equity") or 1000.0)
        return {"principal": principal, "carried": carried,
                "epoch": epoch, "realized": realized,
                "since": realized - epoch,
                # 下单用的权益**不含浮盈**：含浮盈会让比例随行情振荡，
                # 同一笔加仓每轮算出不同数量。
                "equity": principal + carried + (realized - epoch)}

    def _set_sim_principal(self, value: float) -> None:
        """改模拟本金 = 换本金重新跟，历史段盈亏固化保留。"""
        if value <= 0:
            return
        st = self.sim_state()
        if self.store is not None:
            self.store.set("sim_principal", value)
            self.store.set("sim_carried", st["carried"] + st["since"])
            self.store.set("sim_epoch_realized", st["realized"])
        self.cfg["sim_equity"] = value
        self.rule.my_equity = value + st["carried"] + st["since"]
        self._log("INFO",
                  f"模拟本金改为 {value:.2f} U；此前累计盈亏 "
                  f"{st['carried'] + st['since']:+.2f} U 记入历史段，"
                  f"不会被清零")
        self._refresh_sim()

    def _has_old_simulation(self):
        return bool(self.store and self._broker_sig and self._broker_sig[0] == "dry-run"
                    and type(self.broker) is MemoryBroker and self.executor.binance is self.broker
                    and self.engine.pending and self.store.get("broker_scope") == "dry-run:")

    def _archive_old_simulation(self):
        # The caller holds the monitor lock. Recheck everything after the user prompt.
        if not self._has_old_simulation():
            return False
        engine = self.engine
        if (engine.journal.active or engine.journal.deferred or engine.journal.protected
                or engine.journal.residuals or engine.journal.proof_errors or engine.protective_stops
                or engine._cancel_retry or engine.risk_locked):
            return False
        expected = {(p.symbol, str(p.order_id)) for p in engine.pending.values()}
        orders = self.broker.open_orders
        if (len(expected) != len(engine.pending) or len(orders) != len(expected)
                or any(not isinstance(o, dict) for o in orders)
                or expected != {(o.get("symbol"), str(o.get("order_id"))) for o in orders}):
            return False
        if not self.store.archive_old_simulation(expected):
            return False
        engine.pending.clear()
        engine.filled.clear()
        self.broker.restore({})
        return True

    def _switch_broker(self, mode: str, cfg: dict, sig: tuple) -> bool:
        """切模式 / 换凭证时换掉下单端。返回 False 表示缺凭证、本轮跳过。

        换之前必须先把旧账户上的挂单撤掉：不撤就变成没人管理的幽灵单 ——
        带单员平仓时 `_close()` 的 `cancel_all_orders` 会打到新 broker 上，
        旧账户那笔永远留在那里。
        """
        if mode not in ("dry-run", "live", "testnet"):
            return False
        if mode != "dry-run" and not (cfg.get("api_key") and cfg.get("api_secret")):
            return False
        prev = self._broker_sig or ("dry-run", "", "")
        # dry-run → dry-run 不算真正的账户切换：模拟仓不依赖 API Key，
        # key 变了也不该清空账本/持仓。启动首轮 sig 常因为「填了 key 但仍选
        # 模拟」而与初值不同，旧代码会走这里清空 filled + sim_broker_json，
        # 于是重启后账本归零、rebalance 重新挂单（用户报的「成交了重启又
        # 重新挂单等成交」）。只有真正跨越 模拟↔实盘 边界才做隔离。
        same_sim = (prev[0] == "dry-run" and mode == "dry-run")
        import hashlib
        scope = mode + ":" + (hashlib.sha256(sig[1].encode()).hexdigest() if mode != "dry-run" else "")
        restoring = bool(self.store and self.store.get("broker_scope") == scope
                         and not getattr(self, "_scope_loaded", False))
        saved_scope = self.store.get("broker_scope", "") if self.store else ""
        if (not getattr(self, "_scope_loaded", False) and saved_scope and saved_scope != scope
                and (self.engine.journal.active or self.engine.journal.deferred or self.engine.journal.protected
                     or self.engine.pending or self.engine._cancel_retry)):
            self.events.put(("error", "请切到公开监控，停止监控后归档旧模拟挂单。"
                             if self._has_old_simulation() else "旧账户仍有在途订单，请切回原账户进行核对"))
            return False
        if not same_sim and not restoring:
            if (self.engine.journal.active or self.engine.journal.deferred
                    or self.engine.journal.protected or self.engine._cancel_retry):
                self.events.put(("error", "委托待确认，暂时不能切换账户"))
                return False
            for p in list(self.engine.pending.values()):
                try:
                    # 只撤本程序挂的单：用户在账户里自己挂的委托不能动。
                    if not self.engine._cancel_ours(p.symbol):
                        self.events.put(("error", "旧账户撤单未确认，已阻止切换"))
                        return False
                except Exception as e:
                    self.events.put(("log", "WARN",
                                     f"切换前撤单失败 {p.symbol}："
                                     f"{type(e).__name__}: {e}"))
                    return False
            self.engine.pending.clear()
            # 「已跟账本」也必须清：dry-run 跑出来的账本会让实盘账户以为已经
            # 按目标开满（gap<=0），从此永久少开甚至不开。
            self.engine.filled.clear()
            self.engine.journal.clear_manual()
            self.engine._save_filled()
            if self.store is not None:
                self.store.clear_pending()
                # 离开模拟盘就清掉模拟仓的持久化状态：账本刚被清空，若保留
                # broker 持仓快照，切回 dry-run 时会「有持仓、账本为空」而重复
                # 补开。两个账户上下文隔离，切回就是干净空仓。
                self.store.set("sim_broker_json", "")
        if mode == "dry-run":
            # 同为模拟盘时保留已恢复的 broker（里面是本轮启动读回的持仓），
            # 不要 new 一个空壳把持仓丢了。
            if not same_sim:
                self.broker = MemoryBroker(unfilled=False, auto_fill=False)
                self._restore_sim_broker()
            self._broker_sig = sig
            self._pnl_curve = []
            self._pnl_hist = []
            self.events.put(("log", "INFO", "执行模式切换：本地模拟（不下单）"))
            return True
        # 离开模拟盘：把这一段成绩留档，切回来看盈亏页还能对上。
        prev = self._broker_sig or ("dry-run", "", "")
        if prev[0] == "dry-run" and self.store is not None:
            st = self.sim_state()
            import json as _json
            self.store.set("sim_graduation", _json.dumps({
                "ts": time.time(), "mode": mode,
                "principal": st["principal"],
                "pnl": st["carried"] + st["since"],
                "pct": ((st["carried"] + st["since"]) / st["principal"] * 100.0)
                if st["principal"] > 0 else 0.0}))
            self.events.put(("log", "INFO",
                             f"模拟期成绩已留档：本金 {st['principal']:.2f} U，"
                             f"盈亏 {st['carried'] + st['since']:+.2f} U"))
        key, secret = cfg.get("api_key"), cfg.get("api_secret")
        from chatdsn.binance import BinanceService
        self.broker = BinanceService(key, secret, testnet=(mode == "testnet"))
        self._broker_sig = sig
        self.events.put(("log", "INFO",
                         "执行模式切换："
                         + ("测试网" if mode == "testnet" else "实盘")))
        return True

    def _apply_runtime(self, cfg: dict) -> bool:
        """只碰 Python 对象与网络，不碰任何 Qt 控件（可在后台线程跑）。"""
        if cfg.get("mode") not in ("dry-run", "testnet", "live"):
            return False
        try:
            self.engine.limits = Limits.parse(self.cfg)
        except (TypeError, ValueError, OverflowError):
            self.engine.limits = Limits(leverage=0)
        self.rule.improve_pct = cfg["improve_pct"]
        self.rule.slippage_tol_pct = cfg["slippage_tol_pct"]
        self.rule.better_price_enabled = cfg["better_price_enabled"]
        self.rule.rebalance = bool(cfg.get("rebalance", True))
        self.rule.copy_multiplier = parse_multiplier(cfg.get("copy_multiplier", 1))
        try:
            self.rule.leverage = min(125, max(1, int(float(cfg.get("leverage") or 20))))
        except (TypeError, ValueError):
            self.rule.leverage = 20
        # 权益只从交易所读，绝不从 cfg 覆盖：cfg 是 start_polling 时的快照，
        # 里面那个 my_equity 可能还是默认的 10000，每轮把它写回去等于把
        # 「按 92 USDT 等比」变成「按 10000 USDT 等比」——仓位放大 100 倍，
        # 交易所直接以「保证金不足」拒单，表现就是「有成交事件但从不挂单」。
        self.executor.improve_pct = cfg["improve_pct"]
        self.executor.slippage_tol_pct = cfg["slippage_tol_pct"]
        self.executor.better_price_enabled = cfg["better_price_enabled"]

        mode = cfg["mode"]
        # 换模式或换 Key 都必须重建客户端：`base_url` 在 BinanceService 构造时
        # 定死，复用旧对象会出现「下拉框写 live、实际还在打 testnet」——
        # 权益读的是测试网，仓位按错账户等比，账本却按 live 落库。
        sig = (mode, cfg.get("api_key") or "", cfg.get("api_secret") or "")
        if (mode == "dry-run" and self.store and not getattr(self, "_scope_loaded", False)
                and self.store.get("broker_scope", "dry-run:") != "dry-run:"):
            self.events.put(("error", "检测到交易账户的历史账本，请先连接原账户再切换模拟盘"))
            return False
        if sig != self._broker_sig:
            if not self._switch_broker(mode, cfg, sig):
                return False
        if mode == "dry-run":
            self._pnl_avail = 0.0
            # 关键：dry-run 的「我的权益」= 模拟账户权益，不再固定 10000。
            # 以前这里什么都不做，于是输入框写着 1000、引擎按 10000 算、
            # 盈亏账本又按 10000 记 —— 三个数字互相矛盾。
            sim = self.sim_state()
            self.rule.my_equity = max(1.0, sim["equity"])
            self._sim_equity_live = sim["equity"]
            # dry-run 的预算 = 模拟本金：逐仓隔离在模拟盘也要生效，
            # 否则测出来的仓位规模和实盘不是一回事。
            self.engine.margin_budget = max(1.0, sim["equity"])
            try:
                self.engine.liq_guard_pct = float(
                    cfg.get("liq_guard_pct") or 0)
            except (TypeError, ValueError):
                self.engine.liq_guard_pct = 0.0
        else:
            # 真实模式下每轮用账户钱包总额刷新权益。不能依赖「保存并连接」
            # 手动触发：没点过按钮时 Rule.my_equity 会留在默认 10000，
            # 小账户按 10000 等比算会把仓位放大几十倍。
            bal = self.broker.get_balance()
            # 用钱包总额而不是可用余额：可用余额会随持仓占用保证金缩水，
            # 逐轮刷新会让累计仓位越跟越小。
            equity = (float(bal.get("total_balance")
                            or bal.get("available_balance") or 0)
                      if bal else 0.0)
            self._pnl_avail = (float(bal.get("available_balance") or 0.0)
                               if bal else 0.0)
            if isfinite(equity) and equity > 0:
                self._wallet_equity = equity
                # 管理额度：用户可以从账户里「划」一块专门给本程序。
                # 额度 > 可用余额时按可用封顶 —— 不能凭空放大仓位。
                try:
                    cap = float(cfg.get("managed_capital") or 0)
                except (TypeError, ValueError):
                    cap = 0.0
                basis = basis_of(equity, cap)
                # 逐仓预算 = 本交易员的额度。保证金总和不超过它，
                # 「爆仓最多亏这么多」才成立。
                self.engine.margin_budget = basis
                try:
                    self.engine.liq_guard_pct = float(
                        cfg.get("liq_guard_pct") or 0)
                except (TypeError, ValueError):
                    self.engine.liq_guard_pct = 0.0
                self._note_capital_change(cap)
                if cap > 0 and cap > equity:
                    self.events.put(("log", "WARN",
                                     f"管理额度 {cap:.2f} U 超过账户权益 "
                                     f"{equity:.2f} U，按账户权益封顶"))
                if abs(self.rule.my_equity - basis) > 0.01:
                    self.events.put(("log", "INFO",
                                     (f"仓位基数：管理额度 {basis:.2f} U / "
                                      f"账户权益 {equity:.2f} U"
                                      if cap > 0 else
                                      f"账户权益已同步：{equity:.2f} USDT，"
                                      "仓位按此等比计算")))
                self.rule.my_equity = basis
                self._equity_verified = True
            else:
                # 读不到权益就不下单：宁可这一轮不跟，也不能拿旧值/默认值
                # 去算仓位。以前只在「从未验证过」时拦，验证过一次之后就
                # 允许用陈旧权益继续，等于给错误留了后门。
                self.events.put(("error",
                                 "读不到账户可用余额，本轮跳过，"
                                 "避免按错误权益放大仓位"))
                return False
        if self.executor.binance is not self.broker:
            # A snapshot can reach the Qt event queue after another switch.
            self._broker_epoch = getattr(self, "_broker_epoch", 0) + 1
            self.executor.binance = self.broker
            self._sim_ticks.clear()
            self.engine.review.rows.clear()
            self.monitor.changed.set()
        if sig != getattr(self, "_saved_sig", None):
            import hashlib
            scope = mode + ":" + (hashlib.sha256(sig[1].encode()).hexdigest() if mode != "dry-run" else "")
            if self.store:
                self.store.set("broker_scope", scope)
            self._scope_loaded = True
            self._saved_sig = sig
        return True

    # ---------- 账户连接（网络部分在后台线程） ----------

    def _read_marks(self):
        if getattr(self, "_offline", False):
            return {}
        try:
            from api_feed import mark_prices
            return mark_prices()
        except Exception as exc:
            self.events.put(("log", "WARN",
                             f"标记价获取失败，本轮按 marginBalance 口径 · {type(exc).__name__}"))
            return {}

    def _run_engine(self, fills, cfg: dict, meta: dict, *, marks=None) -> dict | None:
        """纯逻辑 + 网络，可在后台线程跑；返回纯数据的 UI 快照。"""
        watching = cfg.get("mode") == "watch"
        if not watching and not self._apply_runtime(cfg):
            return {"error": "本轮未执行，请查看账户状态、订单核对和配置日志"}
        if not watching and meta.get("balance", 0) > 0:
            self.rule.lead_balance = meta["balance"]
        self.last_meta = meta

        # 先铺带单员那一侧；「应开 / 实开」两列要等 process() 之后才有准确
        # 分母（钱包余额）和我方真实持仓，见 _fills_table_rows()。
        base = []
        for f in fills:
            bull = ((f.action == "OPEN" and f.side == "LONG") or
                    (f.action == "CLOSE" and f.side == "SHORT"))
            base.append([
                # 去掉年份：9 列挤在一屏里，全写会截断成「2026-11-13 10:19…」
                f.ts[5:] if len(f.ts) >= 19 else f.ts,
                "开" if f.action == "OPEN" else "平",
                "多" if f.side == "LONG" else "空", f.symbol,
                f"{f.price:.5f}", f"{f.qty:.5f}", f"{f.notional:.2f}",
                "POS" if bull else "NEG"])

        # 基线判断下沉到 CopyEngine：它带 portfolio_id，能识别换人并重置起点，
        # 还能用 follow_start_wall 保证历史事件在 seen TTL 淘汰后不复活。
        if marks is None:
            marks = self._read_marks()
        if watching:
            return self._public_snapshot(fills, cfg, meta, marks, base)
        # 撮合必须在 process 之前：引擎 _open() 会读 get_positions() 算「还差
        # 多少」，先撮合才能把本轮成交算进已有仓位，否则会重复挂单。
        if isinstance(self.broker, MemoryBroker) and marks:
            got = self.broker.match_orders(marks)
            if got:
                self.events.put(("log", "INFO",
                                 f"模拟撮合成交：{', '.join(got)}"))
        # 已实现亏损必须在 process 之前回填：engine.realized_loss 只在
        # _record_pnl（process 之后）更新，重启首轮还是 0，_fit_to_budget
        # 会按满额预算开仓，把「亏光就停」的约束放宽一轮。先从库里读回。
        if self.store is not None:
            try:
                _mode = str(cfg.get("mode") or "dry-run")
                self.engine.realized_loss = max(
                    0.0, -float(self.store.pnl_realized(_mode) or 0.0))
            except Exception:
                pass
        timing = meta.get("timing") or {}
        if timing:
            timing["dispatch_ms"] = round(1000 * (time.monotonic() - timing["received"]))
        result = self.engine.process(fills,
                                     lead_balance=meta.get("balance"),
                                     marks=marks,
                                     follow=self.following,
                                     entry_deadline=timing.get("entry_deadline"))
        self.engine.review.attach_observations(timing.get("points") or {})
        # 撮合 + 下单都在 process 前后完成了，把模拟仓的持仓/挂单落盘 ——
        # 否则重启后 engine 的账本恢复了、broker 却空仓，撮合和对账全乱。
        self._save_sim_broker()
        ws = (self.engine.state().get("wallet") or {})
        metrics = {
            "balance": self.rule.lead_balance,
            "my_equity": self.rule.my_equity,
            "wallet": ws.get("wallet", 0.0),
            "unrealized": ws.get("unrealized", 0.0),
            "margin_balance": ws.get("margin_balance", 0.0),
            "anchored": ws.get("anchored", False),
            "wallet_missing": ws.get("missing") or [],
            "pending": len(self.engine.pending),
            "mode": self.executor.price_mode_text(),
        }
        pending = self.engine.state()["pending"]
        # 持仓只读一次：引擎线程读，界面线程（仓位管理）直接用这份快照。
        # 界面线程里再调一次 get_positions() 就是一次签名 REST，会把界面卡住。
        try:
            positions = self.engine.read_inventory()
        except Exception:
            return {"error": "无法确认当前持仓，显示数据可能已过期"}
        rows = self._fills_table_rows(fills, base, positions, marks=marks)
        self._last_marks = dict(marks or {})
        # 盈亏账本单独兜一层异常：记账失败绝不能把这一轮的跟单结果吞掉。
        try:
            pnl = self._record_pnl(cfg, result["actions"], positions,
                                   marks, ws, fills)
        except Exception as e:
            pnl = {"mode": cfg["mode"], "curve": [], "pos_rows": []}
            self.events.put(("log", "WARN",
                             f"盈亏记录失败（不影响跟单）："
                             f"{type(e).__name__}: {e}"))
        comparison = capture_positions(self.engine, positions, self._sim_ticks)
        return {"broker_epoch": getattr(self, "_broker_epoch", 0),
                "reviews": dict(self.engine.review.rows), "marks": dict(marks or {}),
                "comparison": comparison, "captured": timing.get("received", time.monotonic()),
                "baseline": result.get("baseline", False),
                "baseline_count": result.get("baseline_count", 0),
                "result": result, "rows": rows, "fills": fills,
                "positions": positions,
                "actions": result["actions"],
                "signals": result.get("signals", []),
                "pending": pending, "pid": cfg.get("portfolio_id"),
                "metrics": metrics, "meta": meta, "pnl": pnl}

    def _public_snapshot(self, fills, cfg, meta, marks, base):
        """Public signal monitoring never reconciles, switches or writes an account."""
        from position_ledger import replay, wallet_state
        timing = meta.get("timing") or {}
        if "received" in timing:
            timing["dispatch_ms"] = round(1000 * (time.monotonic() - timing["received"]))
        points = timing.get("points", {})
        new = {id(point) for point in timing.get("new", ())}
        signals = [dict(key=f.key, ts=f.ts, action=f.action, side=f.side, symbol=f.symbol,
                        price=f.price, qty=f.qty, notional=f.notional, realized_pnl=f.realized_pnl)
                   for f in fills if id(points.get(f.key)) in new]
        rep = replay(fills)
        ws = wallet_state(rep, meta.get("balance", 0), marks)
        wallet = ws.wallet if ws.margin_balance > 0 and not ws.missing else 0.
        metrics = dict(wallet=wallet, balance=ws.margin_balance, unrealized=ws.unrealized,
                       pending=0, mode="watch")
        rows = [tuple(row[:7]) + ("—", "—", row[7])
                for _, row in sorted(zip(fills, base), key=lambda pair: pair[0].ts, reverse=True)]
        return dict(broker_epoch=self._broker_epoch, pid=cfg["portfolio_id"], public_replay=rep,
                    meta=meta, metrics=metrics, captured=timing.get("received", time.monotonic()),
                    signals=signals, actions=[], fills=fills, rows=rows, marks=marks, positions=[],
                    pnl=dict(mode="watch", lead_wallet=wallet), pending=[], reviews={})

    def _record_pnl(self, cfg: dict, actions: list, positions: list,
                    marks: dict, ws: dict, fills: list) -> dict:
        """把本轮持仓 / 动作记进 state.db，并回读曲线交给界面。

        跑在引擎线程：StateStore 是 `check_same_thread=False` + 内部锁，
        和引擎的其他调用串行，界面线程不会被 IO 卡住。

        曲线是**事件驱动**的，不是定时采样：只有成交（开/平/撤）、权益实际
        变化超过 0.1%，或距上次超过 15 分钟（保底锚点）才落一行。
        币安的资产曲线也是这个口径 —— 两次交易之间本来就该是一条平线，
        按 10 秒采样只是把同一条直线切成一万个点，既没用又费 IO。
        """
        mode = str(cfg.get("mode") or "dry-run")
        ts = time.time()
        merged = dict(marks or {})
        for f in fills:                     # 缺标记价时用最新成交价兜底
            merged.setdefault(f.symbol, f.price)

        lead_exposure = 0.0
        rep = getattr(self.engine, "_replay", None)
        if rep is not None:
            lead_exposure = sum(float(t.get("notional") or 0.0)
                                for t in rep.totals.values())

        snap, pos_rows = pnl_snapshot(
            positions, merged, equity=self.rule.my_equity,
            avail=self._pnl_avail, leverage=self.rule.leverage,
            lead_wallet=self.engine.lead_wallet or 0.0,
            lead_unreal=float(ws.get("unrealized") or 0.0),
            lead_exposure=lead_exposure, ts=ts)
        trades = trades_from_actions(actions, ts, self._last_positions, merged)

        curve: list = []
        hist: list = []
        realized = 0.0
        if self.store is not None:
            if trades:
                self.store.save_trades(mode, trades)
            # 权益动了多少才算「一次变化」：0.5 U 或 0.1%，取大者。
            # 浮盈每轮都在跳，用绝对值阈值会把噪声也记下来。
            moved = abs(snap["equity"] - self._pnl_last_equity)
            material = (not self._pnl_curve
                        or moved >= max(0.5, abs(self._pnl_last_equity) * 0.001)
                        or ts - self._pnl_last_write >= 900.0)
            wrote = bool(trades) or material
            if wrote:
                self.store.save_pnl(mode, snap, pos_rows)
                self._pnl_last_write = ts
                self._pnl_last_equity = snap["equity"]
            if ts - self._pnl_last_prune >= 86400.0:
                self._pnl_last_prune = ts
                self.store.prune_pnl()
            # 只在写过库（或首次）时回读；其余轮次用缓存，
            # 不再每 10 秒从 SQLite 拉 800 行构造 800 个 dict。
            if wrote or not self._pnl_curve:
                if mode == "dry-run":
                    since = float(self.store.get("sim_rebased_at", 0) or 0)
                else:
                    # 额度变更会换本金：不打水位的话曲线会在两轮之间从
                    # 1000 台阶掉到 50，累计盈亏直接变成 -950。
                    since = float(self.store.get("live_rebased_at", 0) or 0)
                # 点变稀疏了，窗口从 800 提到 2000：现在 2000 点能覆盖
                # 很长一段历史，而不是过去那种 800 点只有 6 小时。
                self._pnl_curve = self.store.load_pnl_curve(
                    mode, since_ts=since, limit=2000)
                self._pnl_hist = self.store.load_pnl_trades(mode, limit=120)
                self._pnl_realized = self.store.pnl_realized(mode)
            curve = list(self._pnl_curve)
            hist = self._pnl_hist
            realized = self._pnl_realized
            # 曲线尾巴补一个「此刻」的点：否则图上最后一个点会停在
            # 上一次落库的位置，看着像程序停了。
            if curve:
                tail = dict(curve[-1])
                tail.update(ts=ts, equity=snap["equity"],
                            unreal=snap["unreal"])
                if (abs(tail["unreal"] - curve[-1]["unreal"]) > 1e-9
                        or abs(tail["equity"] - curve[-1]["equity"]) > 1e-9):
                    curve.append(tail)
            else:
                curve = [snap]
        # 已实现亏损回填给引擎：预算 = 额度 − 已占保证金 − 已实现亏损。
        # 不扣这一项的话，一次强平把仓位清零后预算立刻回满，
        # 「投 100 U 最多亏 100 U」会变成连亏 300。
        try:
            self.engine.realized_loss = max(0.0, -float(realized or 0.0))
        except Exception:
            pass
        return {"mode": mode, "curve": curve, "trades": hist,
                "pos_rows": pos_rows, "unreal": snap["unreal"],
                "realized": realized}

    def _symbol_steps(self, symbol):
        """Cache verified precision only. Missing data must not produce a target."""
        if symbol not in self._sim_ticks:
            try:
                tick = self.executor.price_step_of(symbol)
                step = entry_step(self.broker, symbol)
                if tick > 0 and step > 0:
                    self._sim_ticks[symbol] = (tick, step)
            except Exception:
                pass
        return self._sim_ticks.get(symbol, (0, 0))

    def _fills_table_rows(self, fills, base, positions=None, marks=None) -> list:
        """给成交事件表补上「应开 / 实开」两列。

        两列都是**名义 USDT**，不是数量 —— 数量随币价变化，名义才是等比口径。
        应开 = 他**这笔开完之后**的累计名义，按等比折成我该持的名义。
               用的是全量重放给出的累计名义与累计均价（rep.open_context），
               跟引擎 _open() 完全同一套输入 —— 所以他分三笔加仓时，
               三行显示的是 12.5 / 37.5 / 50 这种累计值，不是三笔各 12.5。
               按单笔算会让人以为「三笔加起来 50，怎么只开了 25」。
        实开 = 交易所里该品种我当前真实持仓的名义（数量 × 我的开仓均价）。
        """
        wallet = self.engine.lead_wallet or self.rule.lead_balance
        equity = self.rule.my_equity
        # 我方持仓：数量 + 开仓均价。名义 = 数量 × 均价（entry_price 拿不到时
        # 用这批流水里该品种的最新成交价兜底，dry-run 的模拟持仓就是 0）。
        mine = {}
        last_px = {}
        for f in fills:
            last_px[f.symbol] = f.price
        try:
            held = (positions if positions is not None
                    else self.broker.get_positions() or [])
            for p in held:
                qty = abs(float(p.get("quantity", 0)))
                px = abs(float(p.get("entry_price", 0) or 0)) or \
                    last_px.get(p["symbol"], 0.0)
                key = (p["symbol"], p.get("side"))
                mine[key] = mine.get(key, 0.0) + qty * px
        except Exception:
            pass
        rep = getattr(self.engine, "_replay", None)
        ctx_map = rep.open_context if rep is not None else {}
        # 最新一条排最前：成交事件是流水，越新越该先看到。
        # 按 Fill.ts（完整时间戳，带年份）排，不按展示用的 "11-13 10:19:42"，
        # 否则跨年时 "12-31" 会排到 "01-01" 前面。
        pairs = sorted(zip(fills, base), key=lambda x: x[0].ts, reverse=True)
        rows = []
        for f, cells in pairs:
            want = "—"
            if f.action == "OPEN" and wallet > 0 and equity > 0:
                ctx = ctx_map.get(f.key, {})
                tick, step = self._symbol_steps(f.symbol)
                t = target_position(
                    float(ctx.get("notional", f.notional)),
                    float(ctx.get("qty", f.qty)), f.side, wallet, equity,
                    tick, step, self.rule,
                    live_price=float((marks or {}).get(f.symbol, 0.0) or 0.0)) if tick and step else None
                if t:
                    want = f"{t['target_notional']:.2f}"
            got = f"{mine.get((f.symbol, f.side), 0.0):.2f}"
            rows.append(tuple(cells[:7]) + (want, got, cells[7]))
        return rows

    def _engine_worker(self, fills, cfg: dict, meta: dict):
        generation = meta.get("_generation", self._generation)
        def fail(message):
            self.events.put(("sync_error", generation, id(cfg), message))
        def obsolete():
            return (self.monitor.exit.is_set() or cfg is not self._cfg
                    or generation != self._generation)
        try:
            if obsolete():
                return
            # Public market data has no account state. Keep network latency
            # outside the critical section shared with the risk monitor.
            started = time.monotonic()
            marks = self._read_marks()
            ready = time.monotonic()
            with self.monitor.lock:
                if obsolete():
                    return
                locked = time.monotonic()
                timing = meta.get("timing")
                if timing:
                    timing.update(marks_ms=round((ready - started) * 1000),
                                  lock_ms=round((locked - ready) * 1000))
                # Discard a snapshot that waited beyond the public cache TTL.
                if locked - ready > 5:
                    marks = {}
                snap = self._run_engine(fills, cfg, meta, marks=marks)
                if obsolete():
                    return
                if snap is not None:
                    snap["generation"] = generation
                    snap["config_id"] = id(cfg)
                if snap is not None and not snap.get("error"):
                    # Queue in lock order so a newer account push cannot be overwritten.
                    self.events.put(("snapshot", snap))
            if snap is None:
                fail("执行配置无效，本轮跳过")
            elif snap.get("error"):
                fail(snap["error"])
        except Exception as e:
            fail(f"引擎执行失败: {type(e).__name__}: {e}")
        finally:
            self.events.put(("engine_done",))
