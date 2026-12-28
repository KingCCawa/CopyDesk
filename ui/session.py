"""Session controls. Every entry into copy mode requires a current monitor snapshot."""
import time
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout, QGridLayout)
import i18n
from ui.widgets import MODE_SHORT, card, label, repolish


class StartReview(QDialog):
    """Destructive choices are never the default action."""
    def __init__(self, app, cfg):
        super().__init__(app)
        mode = cfg["mode"]
        t = i18n.translate
        self.setWindowTitle(t("启动前核对"))
        self.setMinimumWidth(460)
        self.setMaximumWidth(540)
        body = QVBoxLayout(self)
        body.setContentsMargins(24, 22, 24, 22)
        body.setSpacing(16)
        title = label(t("确认启动" + MODE_SHORT[mode] + "跟单"), "pageTitle")
        if mode == "live":
            title.setProperty("state", "danger")
        body.addWidget(title)
        box, content = card(16)
        body.addWidget(box)
        if getattr(app, "_comparison", None):
            preview = QPushButton(t("按品种预览补差"))
            preview.clicked.connect(lambda: self._preview(app))
            body.addWidget(preview)
        grid = QGridLayout()
        grid.setVerticalSpacing(12)
        grid.setHorizontalSpacing(24)
        grid.setColumnStretch(1, 1)
        content.addLayout(grid)
        limits = app.engine.limits
        cap = lambda v: f"{v:,.2f} USDT" if v else "未设上限"
        pct = cfg["liq_guard_pct"]
        policy = "更优价" if cfg["better_price_enabled"] else "滑点容差"
        offset = cfg["improve_pct"] if cfg["better_price_enabled"] else cfg["slippage_tol_pct"]
        summary = (
            ("带单员 ID", cfg["portfolio_id"]),
            ("执行环境", MODE_SHORT[mode] + "  ·  " + mode),
            ("本轮资金基数", f"{app.rule.my_equity:,.2f} USDT"),
            ("跟单倍数", f"{cfg['copy_multiplier']} ×"),
            ("下单杠杆", f"{cfg['leverage']} ×"),
            ("入场方式", f"{policy}  {offset:.2%}"),
            ("单品种名义上限", cap(limits.per_symbol)),
            ("总名义上限", cap(limits.total)),
            ("止损线", f"{pct:g}%" if pct else "关闭"),
            ("开仓有效期", f"{app.rule.signal_max_age_s} 秒"),
            ("对账补差", "开启" if cfg["rebalance"] else "关闭"),
            ("未成交入场单", f"{len(app.engine.pending)} 笔"),
        )
        for row, (name, value) in enumerate(summary):
            grid.addWidget(label(name, "caption"), row, 0)
            val = label(value, "section")
            val.setTextFormat(Qt.PlainText)
            val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            grid.addWidget(val, row, 1)
        warning = {"live": "将使用真实资金下单。", "testnet": "将向测试网提交委托。",
                   "dry-run": "只在本机模拟撮合。"}[mode]
        if cfg["copy_multiplier"] > 1:
            alert = label(i18n.translate("倍数会放大开仓和补差目标，保证金不足时缩量或跳过。已有挂单不会自动调整。"), "help")
            alert.setWordWrap(True)
            alert.setProperty("state", "danger")
            body.addWidget(alert)
        warnings = [t(warning)]
        if mode != "dry-run":
            warnings.append(t("新开仓超限时按交易对档位降低杠杆。保证金不足会缩量或跳过，无法核实则跳过。"))
        if cfg["copy_multiplier"] < 1:
            warnings.append(t("缩小倍数不会自动撤单或缩减已有仓位。"))
        if int(float(cfg["leverage"])) >= 50:
            warnings.append(t("高杠杆下，逐仓初始保证金缓冲更小。"))
            warnings.append(t("提高杠杆可能放大受保证金限制的实际仓位。"))
        if app.engine.follow_history_positions:
            warnings.append(t("首次同步可能跟随有效期内的未平仓位。"))
        if app.engine.risk_locked or app.engine._liq_blocked:
            warnings.append(t("本次确认会解除已有风控锁。"))
        if app.engine.journal.deferred:
            warnings.append(f"{len(app.engine.journal.deferred)} " + t("笔平仓待处理，恢复跟单后将重新核实并执行。"))
        if app.engine.journal.residuals:
            warnings.append(t("有未平余量。恢复跟单后，符合条件的全平余量会自动补平一次。"))
        if app.engine.protective_stops:
            warnings.append(t("止损品种暂停加仓。减仓前会撤销止损，剩余仓位需重新设置保护。"))
        warnings.append(t("停止跟单后，已有仓位和挂单仍可能保留。"))
        note = QLabel(" ".join(warnings))
        note.setWordWrap(True)
        body.addWidget(note)
        actions = QHBoxLayout()
        cancel = QPushButton("返回")
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        actions.addStretch()
        self.start = QPushButton("确认实盘跟单" if mode == "live" else "确认启动")
        self.start.setProperty("role", "danger" if mode == "live" else "accent")
        self.start.setAutoDefault(False)
        self.start.clicked.connect(self.accept)
        actions.addWidget(self.start)
        body.addLayout(actions)
        cancel.setDefault(True)
        cancel.setFocus()
        i18n.apply_widget(self)

    def _preview(self, app):
        from core.reconciliation import compare_positions
        from ui.widgets import _qty
        t = i18n.translate
        dialog = QDialog(self)
        dialog.setWindowTitle(t("快照试算"))
        dialog.resize(770, 390)
        layout = QVBoxLayout(dialog)
        table = app._table(("品种", "方向", "目标数量", "已跟账本", "候选补差量", "补差说明"),
                           (116, 64, 104, 100, 110, 174), (Qt.AlignLeft, Qt.AlignCenter,
                            Qt.AlignRight, Qt.AlignRight, Qt.AlignRight, Qt.AlignLeft), stretch_last=False)
        layout.addWidget(table)
        data = app._comparison
        rows = compare_positions(**data, equity=app.rule.my_equity, rule=app.rule) if data else []
        table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            fields = (row.symbol, "多" if row.side == "LONG" else "空",
                      "—" if row.target is None else _qty(row.target), _qty(row.booked),
                      "—" if row.top_up is None else _qty(row.top_up), row.reason)
            for j, field in enumerate(fields):
                table.setItem(i, j, app._mk_item(field, table._aligns[j]))
        hint = label("目标含全部可见仓位。候选补差量按同步时有效批次估算，未扣除保证金与风控限额。试算不下单。", "help")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        back = QPushButton(t("返回"))
        back.clicked.connect(dialog.accept)
        layout.addWidget(back)
        i18n.apply_widget(dialog)
        dialog.exec()


class SessionMixin:
    def _explain(self, message):
        self.statusBar().showMessage(i18n.translate(message), 6000)
        self._log("WARN", message)

    def _set_poll_button(self, running):
        i18n.set_text(self.poll_btn, "停止监控" if running else "开始监控")
        self.poll_btn.setProperty("role", "secondary" if running else "accent")
        repolish(self.poll_btn)
        self.follow_btn.setVisible(self.following or (running and self.mode_box.currentData() != "watch"))
        self.refresh_btn.setVisible(not self.following)
        self.mode_box.setEnabled(not (running or self.following))
        self.archive_btn.setEnabled(not (running or self.following))

    def _set_follow(self, on, reason="", *, log=True):
        changed = bool(on) != self.following
        if on and not self.following:
            self.live_series.reset()
        self.following = bool(on)
        if hasattr(self, "engine"):
            self.engine.set_follow_enabled(on)
            self.monitor.changed.set()
        if hasattr(self, "workspace"):
            self.workspace.sync()
        self.follow_btn.setText("停止跟单" if on else "检查并跟单")
        self.follow_btn.setProperty("role", "danger" if on else "accent")
        repolish(self.follow_btn)
        self._set_poll_button(self.running.is_set())
        for name in ("edit_key", "edit_secret", "edit_pid", "apply_lead_btn", "pick_lead_btn", "probe_env",
                     "connect_btn", "cb_better", "edit_improve", "edit_slip",
                     "edit_leverage", "multiplier_box", "edit_liq_guard", "cb_rebalance"):
            control = getattr(self, name, None)
            if control is not None:
                control.setEnabled(not on)
        if "signal_max_age_s" in self._inputs:
            self._inputs["signal_max_age_s"].setEnabled(not on)
        if not log:
            return
        if changed:
            risk = not on and reason in ("触发风险限制", "触发爆仓/回撤止损", "后台风控触发")
            action = "RISK_STOP" if risk else ("START" if on else "STOP")
            self._notify("Binance", self.mode_box.currentData(), "risk" if risk else "status",
                         [(action, "", "")])
        if on:
            self._log("INFO", "跟单已启动")
        else:
            msg = "跟单已停止。请核对原有持仓与挂单。"
            self._log("WARN" if reason else "INFO", msg + reason)
            self.statusBar().showMessage(i18n.translate(msg), 5000)

    def _snapshot_matches(self, cfg):
        return (self._snapshot_pid == cfg["portfolio_id"]
                and self._snapshot_key == self.runtime.key and bool(self._snapshot_time))

    def _preflight_issue(self, cfg):
        if not self.running.is_set():
            return "请先开始监控。"
        if cfg and cfg.get("mode") == "watch":
            return "公开监控不能下单，请先选择交易账户。"
        if self._sync_failed:
            return "最近一次同步失败，请先恢复连接。"
        if self.runtime.engine_busy or self.runtime.fetch_busy:
            return "正在同步，请稍后重试。"
        if self._inputs["signal_max_age_s"].text().strip() != str(self.rule.signal_max_age_s):
            return "开仓信号有效期已变动，请先保存风控限制。"
        if not cfg or cfg != self.runtime.config:
            return "参数有变更，请先保存并等待下一轮同步。"
        if cfg["copy_multiplier"] != self.rule.copy_multiplier:
            return "跟单倍数有变更，请保存并重新同步。"
        if not self._account_matches():
            return "账户未同步，请确认执行环境。"
        if not self._snapshot_matches(cfg):
            return "请等待当前账户和带单员完成同步。"
        if time.monotonic() - self._snapshot_time > self._freshness_limit():
            return "数据已过期，请先同步一次。"
        if not self._comparison or not self._comparison["wallet"] > 0 or not self.rule.my_equity > 0:
            return "资金基数不可用，请等待下一轮同步。"
        engine = self.engine
        if engine.journal.active or engine._cancel_retry or not engine.orders_ready:
            return "订单尚未核实，请查看风控中心。"
        if not 0 < int(float(cfg["leverage"])) <= engine.limits.leverage:
            return "下单杠杆超过允许范围，请检查风控限制。"
        return ""

    def _freshness_limit(self):
        return max(30, 2 * float(self.cfg.get("poll_interval_s") or 5))

    def _confirm_start(self, cfg):
        return StartReview(self, cfg).exec() == QDialog.Accepted

    def toggle_follow(self, *_):
        if self.following:
            self._set_follow(False)
            return
        cfg = self._collect_config()
        issue = self._preflight_issue(cfg)
        if issue:
            self._explain(issue)
            return
        engine = self.engine
        def reviewed():
            return (self._broker_epoch, self.runtime.key, engine.risk_locked,
                    frozenset(engine._liq_blocked), tuple(engine.pending), engine.limits,
                    engine.follow_history_positions, tuple(engine.journal.deferred),
                    tuple((s, r["cid"], r["status"]) for s, r in engine.protective_stops.items()),
                    tuple((s, r["cid"]) for s, r in engine.journal.residuals.items()))
        key = reviewed()
        if not self._confirm_start(cfg):
            return
        if not self.monitor.lock.acquire(blocking=False):
            self._explain("账户正在核对，请稍后重试。")
            return
        try:
            issue = self._preflight_issue(cfg)
            if issue or self._collect_config() != cfg or reviewed() != key:
                self._explain(issue or "交易条件有变化，请重新核对。")
                return
            engine.resume_follow()
            if not (engine.pending or engine.filled or engine.journal.protected or engine.journal.deferred):
                engine.begin_following(str(cfg["portfolio_id"]))
            # Invalidate monitor-only fetches that began before the user consented.
            self.runtime.configure(cfg)
            self._set_follow(True)
        except Exception as exc:
            self._set_follow(False)
            self._explain(f"未能启动跟单 · {exc}")
        finally:
            self.monitor.lock.release()

    def _sync_age(self):
        self.workspace.status_page.refresh()
        if self._sync_failed:
            text, state = "同步失败", "danger"
        elif self.runtime.fetch_busy:
            text, state = "同步中…", "idle"
        elif not self._snapshot_time:
            text = "等待同步" if self.running.is_set() else "尚未同步"
            state = "idle"
        else:
            age = max(0, int(time.monotonic() - self._snapshot_time))
            stale = age > self._freshness_limit()
            elapsed = f"{age} 秒" if age < 60 else f"{age//60} 分钟"
            text = ("数据过期 · " if stale else "同步于 ") + elapsed + "前"
            state = "danger" if stale else "idle"
        text = i18n.translate(text)
        if self.sync_age.text() != text:
            self.sync_age.setText(text)
        if self.sync_age.property("state") != state:
            self.sync_age.setProperty("state", state)
            repolish(self.sync_age)
