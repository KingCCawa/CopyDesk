"""Positions and open orders share filters, read-only navigation and masked export."""
from datetime import datetime
from decimal import Decimal
import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QDialog, QHBoxLayout, QPushButton, QTableWidgetItem, QVBoxLayout

import i18n
from core.okx_account import compare, exposure
from core.okx_review import csv_bytes
from theme_qss import CURRENT
from ui.okx_activity import ReportBase, fmt, local_time, money
from ui.table import DataTable
from ui.widgets import CheckBox, ComboBox, card, label


def order_age(seconds):
    if seconds is None:
        return "—"
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:02}:{minutes:02}:{secs:02}"


def order_progress(percent):
    if 0 < percent < Decimal("0.01"):
        return "<0.01%"
    if Decimal("99.99") < percent < 100:
        return ">99.99%"
    return f"{percent:.2f}%"


class AccountBook(ReportBase):
    open_fills = Signal(str)
    snapshot_changed = Signal(bool)

    def __init__(self, kind):
        super().__init__(kind)
        self.orders = kind == "pending"
        if self.orders:
            choices = ("全部挂单", "买入", "卖出", "部分成交", "只减仓")
            titles = ("当前挂单", "买入", "卖出", "部分成交")
            self.heads = ["合约", "买卖", "持仓方向", "状态", "挂单时长", "成交进度", "委托价", "剩余张数", "已成交张数", "委托张数",
                          "委托类型", "只减仓", "委托时间", "更新时间", "订单号"]
            widths = [165, 68, 85, 115, 110, 110, 100, 106, 103, 95, 112, 108, 190, 190, 210]
            self.right = range(4, 10)
            self.empty = "当前无未成交挂单"
        else:
            choices = ("全部持仓", "多", "空", "逐仓", "全仓")
            titles = ("持仓笔数", "多仓 / 空仓", "总名义价值 USD", "浮动盈亏")
            self.heads = ["合约", "方向", "保证金模式", "杠杆", "张数", "开仓均价", "标记价", "浮动盈亏",
                          "名义价值 USD", "预估强平价", "更新时间"]
            widths = [155, 68, 94, 90, 89, 115, 107, 151, 132, 120, 195]
            self.right = range(3, 10)
            self.empty = "当前没有永续合约持仓"
        self.filter = ComboBox()
        self.filter.setMinimumWidth(164)
        for choice in choices:
            self.filter.addItem(choice, choice)
        self.filter.currentIndexChanged.connect(self.render)
        self.tools.addWidget(self.filter)
        if self.orders:
            self.age = ComboBox()
            self.age.setMinimumWidth(152)
            self.age.setAccessibleName("挂单时长")
            for text, seconds in (("全部时长", 0), ("至少 5 分钟", 300), ("至少 30 分钟", 1800),
                                  ("至少 1 小时", 3600), ("至少 1 天", 86400), ("时长未知", -1)):
                self.age.addItem(text, seconds)
            self.age.currentIndexChanged.connect(self.render)
            self.tools.addWidget(self.age)
            self.oldest = CheckBox("最久优先")
            self.oldest.toggled.connect(self.render)
            self.tools.addWidget(self.oldest)
        self.related = QPushButton("查看相关成交")
        self.related.clicked.connect(self._open_fills)
        self.tools.addWidget(self.related)
        if not self.orders:
            self.compare = QPushButton("仓位对照")
            self.tools.addWidget(self.compare)
        self.add_export()
        self.hint.setText("按订单号查看已加载的成交。" if self.orders else "按合约查看已加载的成交。")
        strip = QHBoxLayout()
        self.layout().addLayout(strip)
        self.metrics = []
        for title in titles:
            box, column = card(13)
            column.addWidget(label(title, "caption"))
            field = label("—", "h1")
            field.setTextFormat(Qt.PlainText)
            column.addWidget(field)
            strip.addWidget(box, 1)
            self.metrics.append(field)
        self.add_table(self.heads, widths)
        if self.orders:
            self.grid.horizontalHeaderItem(4).setToolTip("从委托创建到本次刷新，按时:分:秒显示。")
            self.grid.horizontalHeaderItem(5).setToolTip("累计成交张数占委托张数的比例。")
        self.grid.setWordWrap(False)
        self.grid.setSelectionMode(self.grid.SelectionMode.SingleSelection)
        self.grid.itemSelectionChanged.connect(self._selection)
        self.grid.cellDoubleClicked.connect(self._open_fills)
        self.visible_rows = []
        self.reset()

    def _selection(self):
        self.related.setEnabled(bool(self.grid.selectedIndexes()))

    def _open_fills(self):
        index = self.grid.currentRow()
        if self.grid.selectedIndexes() and 0 <= index < len(self.visible_rows):
            row = self.visible_rows[index]
            self.open_fills.emit("#" + row.key if self.orders else row.instrument)

    def reset(self, failed=False):
        self.observed = None
        self.received_at = None
        self.snapshot_ms = 0
        if self.orders:
            self.age.setCurrentIndex(0)
            self.oldest.setChecked(False)
        self.filter.setCurrentIndex(0)
        super().reset(failed)
        self.snapshot_changed.emit(failed)

    def show_rows(self, rows):
        self.observed = datetime.now()
        self.snapshot_ms = int(self.observed.timestamp() * 1000)
        self.received_at = time.monotonic()
        super().show_rows(rows)
        self.snapshot_changed.emit(False)

    def _matches(self, r, match, option):
        if match not in r.instrument.casefold() and not (self.orders and match in r.key.casefold()):
            return False
        if self.orders and self.age.currentData():
            age = r.age_seconds(self.snapshot_ms)
            threshold = self.age.currentData()
            if threshold == -1 and age is not None:
                return False
            if threshold > 0 and (age is None or age < threshold):
                return False
        if not self.filter.currentIndex() or option == r.side:
            return True
        if self.orders:
            return option == r.state or (option == "只减仓" and r.reduce_only == "是")
        return option == r.mode

    def _summary(self, rows):
        if self.orders:
            return (len(rows), sum(r.side == "买入" for r in rows), sum(r.side == "卖出" for r in rows),
                    sum(r.state == "部分成交" for r in rows))
        gross, pnl, currency = exposure(rows)
        longs = sum(r.side == "多" for r in rows)
        return len(rows), f"{longs} / {len(rows)-longs}", fmt(gross), money(pnl, currency)

    def _values(self, r, export=False):
        t = i18n.translate if export else str
        if self.orders:
            age = r.age_seconds(self.snapshot_ms)
            cells = (r.instrument, t(r.side), t(r.position), t(r.state), age if export else order_age(age),
                     r.progress if export else order_progress(r.progress), r.price, r.remaining,
                     r.filled, r.size, t(r.kind), t(r.reduce_only), local_time(r.created), local_time(r.updated))
            return (*cells, local_time(self.snapshot_ms, True)) if export else (*cells, r.key)
        lev = r.leverage if export else (fmt(r.leverage) + "×" if r.leverage else "—")
        pnl = r.pnl if export else money(r.pnl, r.currency)
        cells = (r.instrument, t(r.side), t(r.mode), lev, r.size, r.entry, r.mark, pnl,
                 r.notional, r.liquidation, local_time(r.updated))
        return (*cells, r.currency) if export else cells

    def _csv(self):
        heads = [*self.heads, "币种"]
        if self.orders:
            heads = [*self.heads[:-1], "本机采样时间"]
            heads[4:6] = ["已挂秒", "成交进度 %"]
        return csv_bytes([i18n.translate(h) for h in heads],
                         (self._values(r, True) for r in self.visible_rows))

    def render(self):
        match = self.search.text().strip().casefold()
        option = self.filter.currentData()
        grid = self.grid
        index = grid.currentRow()
        selected = (self.visible_rows[index].key if grid.selectedIndexes()
                    and 0 <= index < len(self.visible_rows) else None)
        rows = [r for r in self.rows if self._matches(r, match, option)]
        if self.orders and self.oldest.isChecked():
            rows.sort(key=lambda r: (r.age_seconds(self.snapshot_ms) is None, r.created))
        self.visible_rows = rows
        self.export.setEnabled(bool(rows))
        for field, value in zip(self.metrics, self._summary(rows)):
            field.setText(str(value) if self.stamp.text() else "—")
        if self.stamp.text():
            grid.setEmptyHint("没有符合筛选条件的记录" if self.rows else self.empty)
        grid.clearSelection()
        grid.setRowCount(len(rows))
        for i, r in enumerate(rows):
            for c, value in enumerate(self._values(r)):
                text = fmt(value) if value is None or isinstance(value, Decimal) else value
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                if c in self.right:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if c == 1:
                    item.setForeground(QColor(CURRENT["POS" if r.side in ("多", "买入") else "NEG"]))
                elif not self.orders and c == 7 and r.pnl:
                    item.setForeground(QColor(CURRENT["POS" if r.pnl > 0 else "NEG"]))
                elif self.orders and c == 3 and r.state == "部分成交":
                    item.setForeground(QColor(CURRENT["WARN"]))
                grid.setItem(i, c, item)
            if r.key == selected:
                grid.selectRow(i)
        self._selection()
        if i18n.get_language() == "en":
            i18n.apply_widget(self)


class PositionComparison(QDialog):
    """Freeze both inputs when opened, including their distinct local retrieval times."""
    def __init__(self, parent, snapshot, book, mode):
        super().__init__(parent)
        self.setWindowTitle(i18n.translate("仓位对照"))
        self.resize(746, 456)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        code, public_time, positions = snapshot
        rows, hidden = compare(positions, book.rows)
        en = i18n.get_language() == "en"
        caption = (f"Trader {code}  ·  {public_time:%m-%d %H:%M:%S}     /     "
                   f"{mode}  ·  {book.observed:%m-%d %H:%M:%S}" if en else
                   f"带单员 {code}  ·  {public_time:%m-%d %H:%M:%S}     /     "
                   f"{mode}  ·  {book.observed:%m-%d %H:%M:%S}")
        layout.addWidget(label(caption, "section"))
        toolbar = QHBoxLayout()
        layout.addLayout(toolbar)
        self.only = CheckBox(i18n.translate("仅看单方可见"))
        toolbar.addWidget(self.only)
        toolbar.addStretch()
        toolbar.addWidget(label((f"All positions · {hidden} unidentifiable public rows excluded" if en else
                                 f"全部持仓 · 已排除 {hidden} 条合约或方向不明的公开记录"), "caption"))
        heads = ["合约", "方向", "公开张数", "账户张数", "可见范围"]
        grid = self.grid = DataTable(heads, [174, 85, 136, 136, 154], True)
        grid.setHorizontalHeaderLabels(heads)
        grid.verticalHeader().hide()
        grid.verticalHeader().setDefaultSectionSize(36)
        grid.horizontalHeader().setFixedHeight(35)
        grid.setSelectionBehavior(DataTable.SelectRows)
        grid.setEditTriggers(DataTable.NoEditTriggers)
        grid.setShowGrid(False)
        grid.setEmptyHint("没有可对照的仓位")
        grid.setRowCount(len(rows))
        for i, (inst, side, lead, own, status) in enumerate(rows):
            for c, value in enumerate((inst, side, fmt(lead), fmt(own), status)):
                item = QTableWidgetItem(value)
                if c == 4 and status != "双方可见":
                    item.setForeground(QColor(CURRENT["WARN"]))
                grid.setItem(i, c, item)
        layout.addWidget(grid, 1)
        note = label(("Frozen snapshots taken separately. Public positions can be hidden or delayed. "
                      "Account totals include manual trades. A difference cannot establish a missed fill." if en else
                      "本次对照固定两次查询的结果，按合约和方向汇总。公开仓位可能隐藏或延迟，账户包含手动交易，差异不能证明漏单。"), "caption")
        note.setWordWrap(True)
        layout.addWidget(note)
        i18n.apply_widget(grid)

        unmatched = sum(r[-1] != "双方可见" for r in rows)
        self.only.setText(i18n.translate("仅看单方可见") + f"  ({unmatched})")
        self.only.setEnabled(bool(unmatched))

        def filter_rows(checked):
            for i, row in enumerate(rows):
                grid.setRowHidden(i, checked and row[-1] == "双方可见")

        self.only.toggled.connect(filter_rows)
