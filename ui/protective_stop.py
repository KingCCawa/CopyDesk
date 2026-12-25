"""Manual Binance stop controls. Exchange calls always run through the account worker."""
from decimal import Decimal, InvalidOperation
from math import isfinite

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QInputDialog, QMessageBox, QPushButton, QVBoxLayout
from ui.widgets import ComboBox, MODE_SHORT, label


REDUCTION_NOTE = "主动减仓前会先撤销止损，剩余仓位需要重新设置。"


def choose_stop(parent, mode, records, selected):
    """Return the selected order and operation, without fetching any private data."""
    dialog = QDialog(parent)
    dialog.setWindowTitle(f"币安{mode} · 管理交易所止损")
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

    def update(symbol):
        order = records[symbol]
        direction = {"LONG": "多仓", "SHORT": "空仓"}.get(order["side"], "方向待核实")
        details.setText(f"{direction}   ·   {order['qty']} 张   ·   触发价 {order['price']}\n"
                        f"本地状态   {order['status']}\n客户单号   {order['cid']}")

    picker.currentTextChanged.connect(update)
    update(picker.currentText())
    note = label("这里显示本地记录。请查询交易所状态，在事件日志查看结果。", "help")
    note.setWordWrap(True)
    layout.addWidget(note)
    actions = QHBoxLayout()
    query = QPushButton("查询状态")
    query.setDefault(True)
    remove = QPushButton("撤销止损…")
    remove.setAutoDefault(False)
    close = QPushButton("关闭")
    query.clicked.connect(dialog.accept)
    remove.clicked.connect(lambda: dialog.done(2))
    close.clicked.connect(dialog.reject)
    actions.addWidget(query)
    actions.addWidget(remove)
    actions.addStretch()
    actions.addWidget(close)
    layout.addLayout(actions)
    result = dialog.exec()
    return (picker.currentText(), result == 2) if result else None


class StopControls:
    def _stop_mode(self):
        mode = (self._broker_sig or ("",))[0]
        if mode not in ("live", "testnet"):
            self.statusBar().showMessage("交易所止损仅支持币安测试网和实盘。本地模拟不会发送委托。", 6000)
        elif not self._account_matches():
            self.statusBar().showMessage("请先同步当前执行账户与持仓", 6000)
        else:
            return MODE_SHORT[mode]

    def _arm_selected_stop(self):
        mode = self._stop_mode()
        if not mode:
            return
        epoch = self._shown_epoch
        symbol = self._selected_symbol(self.tree_pnl_pos)
        if not symbol:
            self.statusBar().showMessage("请先选中要保护的持仓", 5000)
            return
        if symbol in self.engine.protective_stops:
            self._manage_stops(selected=symbol)
            return
        scope = self._close_scope(symbol)
        if not scope or not scope.managed or scope.pending_id:
            self.statusBar().showMessage("请核对持仓方向、已成交托管数量及未结入场单", 6000)
            return
        qty = min(scope.managed, scope.quantity)
        direction, relation = ("多仓", "低于") if scope.side == "LONG" else ("空仓", "高于")
        title = f"币安{mode} · {symbol} {direction}"
        value, ok = QInputDialog.getText(
            self, title, f"保护已成交托管仓位 {qty} 张。请输入{relation}当前标记价的止损触发价")
        if not ok:
            return
        try:
            price = float(value)
            if not isfinite(price) or price <= 0 or Decimal(str(price)) != Decimal(value):
                raise ValueError
        except (ValueError, InvalidOperation):
            self.statusBar().showMessage("触发价必须为有效正数，请检查输入和小数位数", 6000)
            return
        if QMessageBox.question(
                self, "确认交易所止损",
                f"{title}\n标记价触及 {price} 时，按市价减仓，最多 {qty} 张。实际成交价可能不同。\n"
                "设置后暂停该品种加仓。退出软件后，交易所止损仍可能生效。\n"
                + REDUCTION_NOTE + "\n确认提交吗？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return

        def send():
            if self._close_scope(symbol) != scope or symbol in self.engine.protective_stops:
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
            self.statusBar().showMessage("当前账户没有由本程序登记的交易所止损单", 6000)
            return
        choice = choose_stop(self, mode, records, selected)
        if not choice:
            return
        symbol, remove = choice
        record = records[symbol]
        if remove and QMessageBox.question(
                self, "确认撤销止损",
                f"币安{mode} · {symbol} {record['side']} · {record['qty']} 张\n"
                f"触发价 {record['price']} · 单号 {record['cid']}\n"
                "撤销后，剩余仓位会失去这笔止损保护。确认撤销吗？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return

        def execute():
            current = self.engine.protective_stops.get(symbol)
            if not current or current.get("cid") != record["cid"]:
                return False, f"{symbol} 止损单已变化，请重新选择"
            return self.engine.remove_stop(symbol) if remove else self.engine.inspect_stop(symbol)

        action = "撤销" if remove else "查询"
        self._manual_async(execute, f"{action} {symbol} 的交易所止损", epoch=epoch, read_only=not remove)
