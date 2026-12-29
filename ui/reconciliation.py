"""Position comparison and local order history. All calculations use a frozen snapshot."""
from math import isfinite
import i18n
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLineEdit, QMessageBox,
                               QPushButton, QStackedWidget, QVBoxLayout, QWidget)
from core.reconciliation import compare_positions
from ui.widgets import CheckBox, _qty, card, label, repolish


class ReconciliationMixin:
    def _build_sim_page(self):
        self._sim_rows, self._sim_ticks = [], {}
        self._comparison = None
        self._checks_rows = []
        self._sim_pin_real = False
        self._preview_equity = None

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        basis, body = card(16)
        self.sim_title = label("仓位对账", "h2")
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(self.sim_title)
        top.addStretch()
        self.sim_eq_cap = label("模拟本金", "caption")
        top.addWidget(self.sim_eq_cap)
        self.edit_sim_equity = QLineEdit("1000")
        self.edit_sim_equity.setAccessibleName("试算本金 USDT")
        self.edit_sim_equity.setFixedWidth(100)
        self.edit_sim_equity.setAlignment(Qt.AlignRight)
        self.edit_sim_equity.returnPressed.connect(self._recalc_sim)
        top.addWidget(self.edit_sim_equity)
        top.addWidget(label("USDT", "caption"))
        self.recalc_btn = QPushButton("试算")
        self.recalc_btn.clicked.connect(self._recalc_sim)
        top.addWidget(self.recalc_btn)
        self.use_equity_btn = QPushButton("按账户权益")
        self.use_equity_btn.clicked.connect(self._sim_use_real_equity)
        top.addWidget(self.use_equity_btn)
        body.addLayout(top)
        body.addSpacing(10)
        self.sim_summary = label("", "caption")
        self.sim_summary.setWordWrap(True)
        body.addWidget(self.sim_summary)
        layout.addWidget(basis)

        bar = QHBoxLayout()
        tabs = QFrame()
        tabs.setObjectName("segments")
        actions = QHBoxLayout(tabs)
        actions.setContentsMargins(3, 3, 3, 3)
        actions.setSpacing(2)
        self.recon_tabs = QStackedWidget()
        self.recon_buttons = []
        for i, caption in enumerate(("仓位差异", "本机流水")):
            btn = QPushButton(caption)
            btn.setCheckable(True)
            btn.setAutoExclusive(True)
            btn.setChecked(i == 0)
            btn.clicked.connect(lambda checked=False, index=i: self.recon_tabs.setCurrentIndex(index))
            self.recon_buttons.append(btn)
            actions.addWidget(btn)
        bar.addWidget(tabs)
        bar.addStretch()
        self.only_drift = CheckBox("只看差异")
        self.only_drift.toggled.connect(self._draw_checks)
        bar.addWidget(self.only_drift)
        layout.addLayout(bar)
        left, center, right = Qt.AlignLeft, Qt.AlignHCenter, Qt.AlignRight
        self.tree_checks = self._table(
            ("品种", "方向", "目标数量", "已跟账本", "实际持仓", "目标差额", "状态", "候选补差量", "补差说明"),
            (110, 65, 88, 88, 90, 90, 130, 102, 170),
            (left, center, right, right, right, right, center, right, left), stretch_last=False)
        self.tree_checks.setAccessibleName("按品种和方向对账")
        self.tree_sim = self._table(
            ("时间", "动作", "品种", "方向", "数量", "价格", "盈亏"),
            (132, 60, 104, 52, 92, 110, 96), (left, center, left, center, right, right, right),
            stretch_last=False)
        self.tree_sim.setEmptyHint("当前环境暂无本机流水")
        self.recon_tabs.addWidget(self.tree_checks)
        self.recon_tabs.addWidget(self.tree_sim)
        layout.addWidget(self.recon_tabs, 1)

        foot = QHBoxLayout()
        self.sim_help = label("", "help")
        self.sim_help.setWordWrap(True)
        foot.addWidget(self.sim_help, 1)
        self.apply_principal_btn = QPushButton("应用模拟本金")
        self.apply_principal_btn.clicked.connect(self._apply_sim_equity_input)
        foot.addWidget(self.apply_principal_btn)
        layout.addLayout(foot)
        self.recon_tabs.currentChanged.connect(self._update_check_help)
        return page

    def _update_check_help(self, *_):
        comparing = self.recon_tabs.currentIndex() == 0
        self.only_drift.setVisible(comparing)
        self.apply_principal_btn.setVisible(comparing and self._preview_equity is not None)
        i18n.set_text(self.sim_help,
            "目标含全部可见仓位。候选补差量按同步时有效批次估算，未扣除保证金与风控限额。试算不下单。"
            if comparing else "本机记录按执行环境区分。请以交易所的最终成交记录为准。")

    def _recalc_sim(self, *_):
        try:
            value = float(self.edit_sim_equity.text().strip())
            if not isfinite(value) or not 0 < value <= 1e9:
                raise ValueError
        except ValueError:
            i18n.set_text(self.sim_summary, "请输入大于 0 且不超过 10 亿的试算本金。")
            self.edit_sim_equity.setFocus()
            return
        if self.mode_box.currentData() != "dry-run":
            return
        self._sim_pin_real = False
        self._preview_equity = value
        self.recon_buttons[0].click()
        self._refresh_sim()

    def _sim_use_real_equity(self, *_):
        self._preview_equity = None
        self._sim_pin_real = True
        self._refresh_sim()

    def _apply_sim_equity_input(self):
        value = self._preview_equity
        if not value or self.mode_box.currentData() != "dry-run" or not self._account_matches():
            return
        if self.following or self.running.is_set() or self.runtime.engine_busy:
            self.statusBar().showMessage(i18n.translate("请先停止监控和跟单，再更改模拟本金。"), 5000)
            return
        if QMessageBox.question(
                self, i18n.translate("应用模拟本金"), i18n.translate(f"将模拟本金改为 {value:,.2f} USDT？历史盈亏会保留。"),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        if not self.monitor.lock.acquire(blocking=False):
            self._explain("账户正在同步，请稍后再试。")
            return
        try:
            if (not self._account_matches() or self.runtime.engine_busy or self.following or
                    self.running.is_set() or self.mode_box.currentData() != "dry-run"):
                return
            self._preview_equity = None
            self._set_sim_principal(value)
        finally:
            self.monitor.lock.release()
        self.statusBar().showMessage(i18n.translate("已更新模拟本金，历史盈亏已保留。"), 3500)

    def _refresh_sim(self, *_):
        self._update_multiplier_hint()
        dry = self.mode_box.currentData() == "dry-run"
        if not dry:
            self._preview_equity = None
        pinned = self._sim_pin_real or not dry
        preview = self._preview_equity
        state = self.sim_state() if dry and not pinned else None
        equity = float(self.rule.my_equity or 0) if pinned else preview or state["equity"]
        i18n.set_text(self.sim_title, "账户权益对账" if pinned else
                               "模拟资金试算" if preview is not None else "模拟资金对账")
        i18n.set_text(self.sim_eq_cap, "账户权益" if not dry else "试算本金")
        self.edit_sim_equity.setReadOnly(not dry)
        self.recalc_btn.setVisible(dry)
        self.use_equity_btn.setVisible(dry)
        if not self.edit_sim_equity.hasFocus() or not dry:
            value = equity if pinned or preview is not None else state["principal"]
            self.edit_sim_equity.setText(f"{value:.12g}")
        if not dry and (self.mode_box.currentData() == "watch" or not self._account_matches()
                        or not self._comparison):
            self.edit_sim_equity.setText("—")
        self._set_sim_trade_rows()
        self._update_check_help()
        data = self._comparison
        self._checks_rows = []
        if self.mode_box.currentData() == "watch":
            i18n.set_text(self.sim_summary, "公开监控不连接交易账户。模拟仓位请查看「模拟跟单」。")
        elif not self._account_matches():
            i18n.set_text(self.sim_summary, "执行账户未同步，请先核对账户并刷新。")
        elif not data:
            i18n.set_text(self.sim_summary, "等待首次同步。获取带单员流水和账户持仓后可逐项核对。")
        else:
            try:
                self._checks_rows = compare_positions(**data, equity=equity, rule=self.rule)
                wallet = data["wallet"]
                bases = {v.get("entry_wallet", wallet) for v in data["totals"].values()}
                if len(bases) == 1:
                    wallet = next(iter(bases))
                scale = f"{equity * self.rule.copy_multiplier / wallet:.6f}" if wallet > 0 and equity > 0 else "—"
                if len(bases) > 1:
                    scale = i18n.translate("按批次计算")
                count = sum(not r.aligned for r in self._checks_rows)
                source = "本程序权益" if pinned else "试算金额" if preview is not None else "模拟权益"
                i18n.set_text(self.sim_summary,
                    f"{source} {equity:,.2f} USDT    ·    {self.rule.copy_multiplier}×    ·    缩放 {scale}    ·    "
                    f"{len(self._checks_rows)} 个方向    ·    {count} 项需核对")
            except (TypeError, ValueError, KeyError, OverflowError):
                i18n.set_text(self.sim_summary, "快照不完整，无法计算差异。请检查事件日志。")
        count = sum(not row.aligned for row in self._checks_rows)
        if hasattr(self, "audit_btn"):
            i18n.set_text(self.audit_btn, f"{count} 项待核对  ›" if count else "查看对账  ›")
        self._draw_checks()

    def _draw_checks(self, *_):
        tokens = self.theme.tokens()
        rows = [r for r in self._checks_rows if not self.only_drift.isChecked() or not r.aligned]
        table = self.tree_checks
        table.setEmptyHint("当前没有差异" if self._checks_rows else "暂无可对账仓位")
        table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            gap = "—" if row.gap is None else ("+" if row.gap > 0 else "") + _qty(row.gap)
            values = (row.symbol, "多" if row.side == "LONG" else "空",
                      "—" if row.target is None else _qty(row.target),
                      _qty(row.booked), _qty(row.actual), gap, row.status,
                      "—" if row.top_up is None else _qty(row.top_up), row.reason)
            for col, value in enumerate(values):
                color = None
                if col == 6:
                    color = tokens["GOOD" if row.aligned else "INK"]
                elif col == 1:
                    color = tokens["POS" if row.side == "LONG" else "NEG"]
                table.setItem(i, col, self._mk_item(value, table._aligns[col],
                                                   mono=2 <= col <= 5, color=color))
        if i18n.get_language() == "en":
            i18n.apply_widget(table)
