"""Manual Binance stop controls. Exchange calls always run through the account worker."""
from decimal import Decimal, InvalidOperation
from math import isfinite

import i18n
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QInputDialog, QMessageBox, QPushButton, QVBoxLayout
from ui.widgets import ComboBox, MODE_SHORT, label


REDUCTION_NOTE = "主动减仓前会先撤销止损，剩余仓位需要重新设置。"


def choose_stop(parent, mode, records, selected):
    """Return the selected order and operation, without fetching any private data."""
    dialog = QDialog(parent)
    dialog.setWindowTitle(i18n.translate(f"币安{mode} · 管理交易所止损"))
    dialog.setMinimumWidth(420)
    layout = QVBoxLayout(dialog)
    layout.setSpacing(12)
    layout.addWidget(label("本程序登记的止损单", "h2"))
    picker = ComboBox()
    picker.addItems(sorted(records))
    if selected in records:
        picker.setCurrentText(selected)
    layout.addWidget(picker)
    details = label()
    details.setTextFormat(Qt.PlainText)
    details.setTextInteractionFlags(Qt.TextSelectableByMouse)
    layout.addWidget(details)

    review = QPushButton()
    remove = QPushButton("撤销止损…")

    def update(symbol):
        order = records[symbol]
        inactive = order.get("inactive", False)
        review.setVisible(inactive or (order["status"] == "待核实" and not order.get("observed")))
        review.setText("确认解除限制…" if inactive else "核实未提交…")
        remove.setEnabled(not inactive)
        direction = {"LONG": "多仓", "SHORT": "空仓"}.get(order["side"], "方向待核实")
        details.setText(f"{direction}   ·   {order['qty']} 张   ·   触发价 {order['price']}\n"
                        f"本地状态   {order['status']}\n客户单号   {order['cid']}")

        i18n.apply_widget(details)
        i18n.apply_widget(review)

    picker.currentTextChanged.connect(update)
    update(picker.currentText())
    note = label("这里显示本地记录。请查询交易所状态，在事件日志查看结果。", "help")
    note.setWordWrap(True)
    layout.addWidget(note)
    actions = QHBoxLayout()
    query = QPushButton("查询状态")
    query.setDefault(True)
    review.setAutoDefault(False)
    review.clicked.connect(lambda: dialog.done(3))
    remove.setAutoDefault(False)
    close = QPushButton("关闭")
    query.clicked.connect(dialog.accept)
    remove.clicked.connect(lambda: dialog.done(2))
    close.clicked.connect(dialog.reject)
    actions.addWidget(query)
    actions.addWidget(remove)
    actions.addWidget(review)
    actions.addStretch()
    actions.addWidget(close)
    layout.addLayout(actions)
    i18n.apply_widget(dialog)
    result = dialog.exec()
    return (picker.currentText(), "review" if result == 3 else result == 2) if result else None


class StopControls:
    def _stop_mode(self):
        mode = (self._broker_sig or ("",))[0]
        if mode not in ("live", "testnet"):
            self.statusBar().showMessage(i18n.translate("交易所止损仅支持币安测试网和实盘。本地模拟不会发送委托。"), 6000)
        elif not self._account_matches():
            self.statusBar().showMessage(i18n.translate("请先同步当前执行账户与持仓"), 6000)
        else:
            return MODE_SHORT[mode]

    def _arm_selected_stop(self):
        mode = self._stop_mode()
        if not mode:
            return
        epoch = self._shown_epoch
        symbol = self._selected_symbol(self.tree_pnl_pos)
        if not symbol:
            self.statusBar().showMessage(i18n.translate("请先选中要保护的持仓"), 5000)
            return
        if self.engine.stop_outstanding(symbol):
            self._manage_stops(selected=symbol)
            return
        scope = self._close_scope(symbol)
        if not scope or not scope.managed or scope.pending_id:
            self.statusBar().showMessage(i18n.translate("请核对持仓方向、已成交托管数量及未结入场单"), 6000)
            return
        qty = min(scope.managed, scope.quantity)
        direction, relation = ("多仓", "低于") if scope.side == "LONG" else ("空仓", "高于")
        title = f"币安{mode} · {symbol} {direction}"
        value, ok = QInputDialog.getText(
            self, i18n.translate(title), i18n.translate(f"保护已成交托管仓位 {qty} 张。请输入{relation}当前标记价的止损触发价"))
        if not ok:
            return
        try:
            price = float(value)
            if not isfinite(price) or price <= 0 or Decimal(str(price)) != Decimal(value):
                raise ValueError
        except (ValueError, InvalidOperation):
            self.statusBar().showMessage(i18n.translate("触发价必须为有效正数，请检查输入和小数位数"), 6000)
            return
        if QMessageBox.question(
                self, i18n.translate("确认交易所止损"),
                i18n.translate(f"{title}\n标记价触及 {price} 时，按市价减仓，最多 {qty} 张。实际成交价可能不同。\n"
                "设置后暂停该品种加仓。退出软件后，交易所止损仍可能生效。\n"
                ) + i18n.translate(REDUCTION_NOTE) + "\n" + i18n.translate("确认提交吗？"),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return

        def send():
            if self._close_scope(symbol) != scope or self.engine.stop_outstanding(symbol):
                return False, f"{symbol} 持仓或委托已变化，请重新核对"
            return self.engine.arm_stop(symbol, scope.side, qty, price)

        self._manual_async(send, f"为 {symbol} {direction}设置交易所止损，触发价 {price}，最多 {qty} 张",
                           epoch=epoch)

    def _manage_stops(self, *, selected=None):
        mode = self._stop_mode()
        if not mode:
            return
        epoch = self._shown_epoch
        records = {sym: row.copy() for sym, row in self.engine.protective_stops.copy().items()}
        if not records:
            self.statusBar().showMessage(i18n.translate("当前账户没有由本程序登记的交易所止损单"), 6000)
            return
        choice = choose_stop(self, mode, records, selected)
        if not choice:
            return
        symbol, remove = choice
        record = records[symbol]
        if remove == "review":
            acknowledge = bool(record.get("inactive"))
            warning = ("确认解除加仓限制后，若跟单仍在运行，后续可能在没有止损的情况下加仓。"
                       if acknowledge else
                       "请先在币安核对条件单、历史成交和持仓。仅在确认这笔止损从未提交时继续。"
                       "程序将再次查询，不会发单。核实后仍暂停加仓。")
            if QMessageBox.question(
                    self, i18n.translate("核对止损记录"), i18n.translate(f"币安{mode} · {symbol} · {record['cid']}\n{warning}"),
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return
            self._manual_async(
                lambda: self.engine.review_stop(symbol, record["cid"], acknowledge=acknowledge),
                f"核对 {symbol} 止损限制", epoch=epoch, read_only=True)
            return
        if remove and QMessageBox.question(
                self, i18n.translate("确认撤销止损"),
                i18n.translate(f"币安{mode} · {symbol} {record['side']} · {record['qty']} 张\n"
                f"触发价 {record['price']} · 单号 {record['cid']}\n"
                "撤销后，剩余仓位会失去这笔止损保护。确认撤销吗？"),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return

        def execute():
            current = self.engine.protective_stops.get(symbol)
            if not current or current.get("cid") != record["cid"]:
                return False, f"{symbol} 止损单已变化，请重新选择"
            return self.engine.remove_stop(symbol) if remove else self.engine.inspect_stop(symbol)

        action = "撤销" if remove else "查询"
        self._manual_async(execute, f"{action} {symbol} 的交易所止损", epoch=epoch, read_only=not remove)
