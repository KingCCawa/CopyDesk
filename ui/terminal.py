"""Compact, theme-aware status strip and risk details."""
import time
import i18n
from PySide6.QtCore import Qt
from ui.widgets import card, hline, scroll_host
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget


def text(value, role):
    item = QLabel(value)
    item.setProperty("role", role)
    return item


class Terminal:
    def __init__(self, app, left):
        self.bar = QWidget()
        row = QHBoxLayout(self.bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)
        self.toggle = QPushButton("收起参数")
        self.toggle.setObjectName("panelToggle")
        self.toggle.clicked.connect(lambda: self.collapse(left))
        self.footer = QWidget()
        foot = QHBoxLayout(self.footer)
        foot.setContentsMargins(0, 0, 16, 0)
        foot.setSpacing(8)
        self.values = [text("—", "caption") for _ in range(5)]
        self.values[0].setObjectName("environment")
        row.addWidget(self.values[0], 0, Qt.AlignVCenter)
        row.addWidget(self.values[1])
        for val, name in zip(self.values[2:], ("入场挂单", "待核实", "网络")):
            foot.addSpacing(12)
            foot.addWidget(text(name, "help"))
            val.setProperty("role", "section")
            foot.addWidget(val)
        self.page, content_host = scroll_host()
        panel = QVBoxLayout(content_host)
        panel.setSizeConstraint(QVBoxLayout.SizeConstraint.SetMinimumSize)
        panel.setContentsMargins(0, 0, 0, 0)
        panel.setSpacing(18)

        cards = QHBoxLayout()
        self.caps = []
        for title in ("单品种上限", "总金额上限", "允许杠杆"):
            box, column = card(16)
            column.addWidget(text(title, "caption"))
            value = text("—", "metric")
            column.addSpacing(8)
            column.addWidget(value)
            self.caps.append(value)
            cards.addWidget(box, 1)
        panel.addLayout(cards)
        groups = QHBoxLayout()
        groups.setSpacing(14)
        panel.addLayout(groups)
        labels = ("保护状态", "后台持仓检查", "成交同步", "管理额度",
                  "已实现净亏损", "风险锁定方向", "待确认委托", "待重试撤单")
        self.details = [text("—", "section") for _ in labels]
        for title, indices, actions in (
            ("账户保护", (0, 3, 4, 5), (("设置风险限制", 6),)),
            ("订单与同步", (1, 2, 6, 7), (("查看挂单", 3), ("事件日志", 4))),
        ):
            box, content = card(18)
            groups.addWidget(box, 1)
            content.addWidget(text(title, "h2"))
            content.addSpacing(16)
            content.addWidget(hline())
            content.addSpacing(16)
            grid = QGridLayout()
            grid.setVerticalSpacing(18)
            grid.setHorizontalSpacing(12)
            grid.setColumnStretch(1, 1)
            for row, i in enumerate(indices):
                grid.addWidget(text(labels[i], "caption"), row, 0, Qt.AlignTop)
                value = self.details[i]
                value.setWordWrap(True)
                value.setMinimumWidth(0)
                value.setMinimumHeight(22)
                value.setAlignment(Qt.AlignRight | Qt.AlignTop)
                value.setTextInteractionFlags(Qt.TextSelectableByMouse)
                grid.addWidget(value, row, 1)
            content.addLayout(grid)
            content.addStretch()
            content.addSpacing(18)
            controls = QHBoxLayout()
            controls.setSpacing(8)
            for caption, target in actions:
                button = QPushButton(caption)
                button.clicked.connect(lambda checked=False, page=target: app.nb.setCurrentIndex(page))
                if target == 6:
                    button.clicked.connect(lambda: app.settings_pages.setCurrentIndex(2))
                controls.addWidget(button)
            controls.addStretch()
            content.addLayout(controls)
        self.unconfirmed, orders = card(18)
        orders.addWidget(text("待核实委托、平仓余量与交易所止损", "h2"))
        orders.addSpacing(10)
        self.order_ids = text("", "section")
        self.order_ids.setTextFormat(Qt.PlainText)
        self.order_ids.setWordWrap(True)
        self.order_ids.setTextInteractionFlags(Qt.TextSelectableByMouse)
        orders.addWidget(self.order_ids)
        self.retry_proof = QPushButton("重新核对成交…")
        self.retry_proof.clicked.connect(app._retry_proof)
        orders.addWidget(self.retry_proof)
        self.resolve = QPushButton("处理平仓余量…")
        self.resolve.clicked.connect(app._manage_residual)
        orders.addWidget(self.resolve)
        self.unconfirmed.hide()
        panel.addWidget(self.unconfirmed)
        note = text("停止跟单后仍可能有未成交委托。请检查挂单和交易所持仓。"
                    "风控触发后，确认订单状态再手动恢复。程序退出后本地风控不再运行。", "help")
        note.setWordWrap(True)
        panel.addWidget(note)
        panel.addStretch()

    def collapse(self, left):
        left.setVisible(left.isHidden())
        i18n.set_text(self.toggle, "展开参数" if left.isHidden() else "收起参数")

    def refresh(self, app):
        engine, monitor = app.engine, app.monitor
        mode = (app._broker_sig or ("-",))[0]
        route = {"direct": "直连", "auto": "自动", "custom": "自定义代理", "system": "系统代理"}
        synced = app._account_matches()
        errors = engine.journal.proof_errors.copy()
        residuals = engine.journal.residuals.copy()
        stops = engine.protective_stops.copy()
        uncertain = sum(row["status"] != "已挂单" for row in stops.values())
        if engine.risk_locked:
            status = "风控锁定"
        elif any(row.get("inactive") for row in stops.values()):
            status = "止损失效 · 暂停加仓"
        elif errors:
            status = "托管成交待核实"
        elif engine.journal.active or uncertain:
            status = "委托待核实"
        elif engine.journal.deferred or residuals:
            status = "平仓待处理"
        elif not synced:
            status = "账户未同步"
        elif app.running.is_set():
            status = "跟单中" if app.following else "仅监控"
        else:
            status = "跟单已开 · 待轮询" if app.following else "已暂停"
        for field, n in zip(self.caps, (engine.limits.per_symbol, engine.limits.total)):
            field.setText(f"{n:,.2f} USDT" if n else "未设置")
        self.caps[2].setText(f"{engine.limits.leverage} ×" if engine.limits.leverage else "设置无效")
        pending_ids = engine.journal.active.copy()
        deferred = engine.journal.deferred.copy()
        count = len(pending_ids) + len(deferred) + len(residuals) + uncertain + len(errors)
        selected = app.mode_box.currentData()
        if selected in ("live", "testnet"):
            mode = selected
        elif mode == "dry-run" or selected == "watch":
            mode = "watch" if selected == "dry-run" else selected
            if selected == "watch" and status == "账户未同步":
                status = "仅监控" if app.running.is_set() else "已暂停"
        values = ({"live": "实盘", "testnet": "测试网", "watch": "公开监控"}.get(mode, "未连接"),
                  "●   " + status, str(len(engine.pending)), str(count),
                  route.get(app.cfg.get("route_mode"), "自动"))
        age = f" · {int(time.monotonic()-monitor.last_check)} 秒前" if monitor.last_check else ""
        lines = [f"{sym}   {row['cid']}" for sym, row in pending_ids.items()]
        self.retry_proof.setVisible(bool(errors))
        for key, reason in sorted(errors.items()):
            lines.append(f"{key.replace('|', ' ')}   {reason}。托管减仓受限，请到币安核对持仓和止损。")
        for row in deferred.values():
            fill = row["fill"]
            lines.append(f"{fill['symbol']}   {fill['side']}   待平 {row['ratio']:.2%}   {fill['ts']}")
        for sym, row in residuals.items():
            kind = {"follow": "跟单", "manual": "手动", "guard": "风控"}[row["kind"]]
            state = ("补平回执待核实" if sym in pending_ids else
                     "核对后可自动补平一次" if row["auto"] else "需手动处理")
            lines.append(f"{sym}   {row['side']}   {kind}余量 {row['qty']:g} 张   {state}")
        self.resolve.setVisible(bool(residuals))
        self.resolve.setEnabled(any(s not in pending_ids for s in residuals))
        for sym, row in stops.items():
            lines.append(f"{sym}   {row['side']}   止损 {row['price']:g} × {row['qty']:g}   "
                         f"{row['status']}   {row['cid']}")
        order_text = "\n".join(lines)
        if self.order_ids.text() != order_text:
            i18n.set_text(self.order_ids, order_text)
            self.unconfirmed.setVisible(bool(order_text))
        details = ("禁止新增委托" if engine.risk_locked or engine.journal.active or not engine.orders_ready
                   else "成交待核实" if errors else "待平仓品种暂停入场" if deferred or residuals else
                   "止损品种暂停加仓" if stops else "无委托锁", monitor.status + age, monitor.stream_status,
                   f"{engine.margin_budget:,.2f} USDT" if engine.margin_budget else "按账户权益",
                   f"{engine.realized_loss:,.2f} USDT",
                   "  ".join(" ".join(k) for k in sorted(engine._liq_blocked)) or "无",
                   f"{count} 笔" if count else "无",
                   ", ".join(sorted(engine._cancel_retry)) or "无")
        for widget, value in zip(self.values + self.details, values + details):
            if widget.text() != value:
                i18n.set_text(widget, value)
                if widget in self.details:
                    widget.setToolTip(value)
                    i18n.apply_widget(widget)
        warning = engine.risk_locked or count or (not synced and mode != "watch")
        severity = "danger" if warning else "ok" if app.running.is_set() else "idle"
        for field, key in ((self.values[0], mode), (self.values[1], severity), (self.values[3], "danger" if count else "idle")):
            if field.property("state") != key:
                field.setProperty("state", key)
                field.style().unpolish(field)
                field.style().polish(field)
                field.update()
