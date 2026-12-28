"""Local, user-initiated CSV exports for trade reviews and paper fills."""
import csv
from datetime import datetime
from io import StringIO

from PySide6.QtCore import QIODevice, QSaveFile
from PySide6.QtWidgets import QFileDialog, QMessageBox, QPushButton

import i18n


def _local_time(seconds):
    if seconds is None:
        return ""
    return datetime.fromtimestamp(seconds).astimezone().isoformat(timespec="milliseconds")


def _cell(value):
    # Keep text from external feeds literal in spreadsheet applications.
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def review_csv(rows, category=""):
    t = i18n.translate
    stream = StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(map(t, ("本机处理时间", "品种", "方向", "执行结果", "分类", "主要原因",
                            "目标数量", "账本已覆盖", "待补量", "委托量", "本笔成交量",
                            "带单员均价", "委托限价", "本笔成交均价", "设置杠杆", "提交杠杆",
                            "本机首见", "发起下单", "下单调用返回", "交易所订单更新",
                            "本机核实终态", "判断次数")))
    for row in rows:
        writer.writerow(map(_cell, (
            _local_time(row.decided), row.symbol, t("多" if row.side == "LONG" else "空"),
            t(row.status), " | ".join(map(t, row.issues)), t(row.reason_for(category)),
            row.target, row.booked, row.requested, row.quantity if row.order_id else None,
            row.executed, row.price, row.limit if row.order_id else None, row.average,
            row.requested_leverage, row.leverage, _local_time(row.seen_at),
            _local_time(row.sent), _local_time(row.returned), _local_time(row.venue_updated),
            _local_time(row.settled), row.attempts)))
    return stream.getvalue().encode("utf-8-sig")


class ExportButton(QPushButton):
    def __init__(self):
        super().__init__("导出 CSV")
        self.setObjectName("textAction")
        self.setToolTip("仅导出当前筛选的复盘记录，不含账户和订单编号。")
        self.clicked.connect(self._save)
        self.set_rows([])

    def set_rows(self, rows, category=""):
        self.rows = rows
        self.category = category
        self.setEnabled(bool(rows))

    def _save(self):
        # A native file chooser can pump events. Freeze the displayed slice first.
        data = review_csv(self.rows, self.category)
        save_csv(self, data, "CopyDesk")


def paper_csv(trades, capital):
    """Include the complete selected ledger, with no trader or account identifiers."""
    t = i18n.translate
    stream = StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(map(t, ("公开订单时间", "品种", "方向", "开/平", "模拟数量", "成交均价",
                            "名义 USDT", "已实现盈亏", "已实现余额", "已实现收益率")))
    realized = 0.
    for trade in trades:
        realized += trade.pnl or 0.
        writer.writerow(map(_cell, (
            _local_time(trade.time), trade.symbol, t("多" if trade.side == "LONG" else "空"),
            t("开仓" if trade.action == "OPEN" else "平仓"), trade.quantity, trade.price,
            trade.quantity * trade.price, trade.pnl, capital + realized, realized / capital)))
    return stream.getvalue().encode("utf-8-sig")


def save_csv(parent, data, prefix):
    name = datetime.now().strftime(prefix + "-%Y%m%d-%H%M%S.csv")
    path, _ = QFileDialog.getSaveFileName(
        parent, i18n.translate("导出 CSV"), name, "CSV (*.csv)")
    if not path:
        return
    target = QSaveFile(path)
    if (not target.open(QIODevice.WriteOnly) or target.write(data) != len(data)
            or not target.commit()):
        QMessageBox.warning(parent, "CopyDesk", i18n.translate("无法保存 CSV，请检查文件权限或关闭已打开的文件。"))
