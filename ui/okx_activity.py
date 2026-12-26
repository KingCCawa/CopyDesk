"""Separate the leader's public events from the user's two private reports."""
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QHBoxLayout, QLineEdit, QPushButton, QTableWidgetItem,
                               QVBoxLayout, QWidget)

import i18n
from core.okx_activity import totals
from theme_qss import CURRENT
from ui.table import DataTable
from ui.widgets import card, label


def fmt(value):
    if value is None:
        return "—"
    if value and abs(value) < 0.00000001:
        return f"{value:.3E}"
    return f"{value:,.8f}".rstrip("0").rstrip(".")


def local_time(ms, precise=False):
    if ms:
        try:
            stamp = datetime.fromtimestamp(ms // 1000).strftime("%Y-%m-%d %H:%M:%S")
            return stamp + (f".{ms % 1000:03d}" if precise else "")
        except (ValueError, OverflowError, OSError):
            pass
    return "—"


def money(value, currency):
    if value is None:
        return "—"
    return fmt(value) + " " + (currency or "?")


def pnl_row(r):
    return (r.name, r.currency or "—", fmt(r.total), fmt(r.today), fmt(r.unrealized),
            fmt(r.margin), fmt(r.allocation), local_time(r.since), r.code)


def event_row(e):
    return (local_time(e.time, True), "开仓" if e.key[0] == "open" else "平仓",
            e.instrument or "未公开", e.side, fmt(e.price),
            fmt(e.leverage) + "×" if e.leverage else "—", money(e.pnl, e.currency))


def fill_row(r):
    return (local_time(r.time, True), r.instrument, r.side, r.position, fmt(r.size),
            fmt(r.price), money(r.pnl, r.currency), money(r.fee, r.currency), r.order or "—")


class Report(QWidget):
    def __init__(self, kind):
        super().__init__()
        self.kind = kind
        self.rows = []
        body = QVBoxLayout(self)
        body.setContentsMargins(0, 4, 0, 0)
        body.setSpacing(12)
        actions = QHBoxLayout()
        body.addLayout(actions)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("筛选昵称或带单员代码" if kind == "pnl" else "筛选合约")
        self.search.textChanged.connect(self.render)
        actions.addWidget(self.search, 1)
        self.stamp = label("", "caption")
        actions.addWidget(self.stamp)
        if kind != "activity":
            self.settings = QPushButton("账户验证")
            self.refresh = QPushButton("刷新账户数据")
            self.refresh.setProperty("role", "accent")
            self.auto = QPushButton("每 15 秒刷新")
            self.auto.setCheckable(True)
            for btn in (self.settings, self.refresh, self.auto):
                btn.setAutoDefault(False)
                actions.addWidget(btn)
        self.metrics = []
        if kind == "pnl":
            strip = QHBoxLayout()
            body.addLayout(strip)
            for title in ("累计跟单盈亏", "今日盈亏", "浮动盈亏", "占用保证金"):
                box, col = card(13)
                col.addWidget(label(title, "caption"))
                field = label("—", "h1")
                field.setTextFormat(Qt.PlainText)
                col.addWidget(field)
                strip.addWidget(box, 1)
                self.metrics.append(field)
            heads = ["带单员", "币种", "累计盈亏", "今日盈亏", "浮动盈亏", "保证金", "总额度", "开始跟单时间", "带单员代码"]
            widths = [156, 76, 114, 114, 118, 108, 108, 194, 196]
            self.right = range(2, 7)
            self.format = pnl_row
            self.empty = "当前账户没有正在跟随的带单员"
        elif kind == "fills":
            heads = ["成交时间", "合约", "买卖", "持仓方向", "张数", "成交价", "已实现盈亏", "手续费", "订单号"]
            widths = [225, 166, 72, 98, 84, 120, 148, 144, 212]
            self.right = range(4, 8)
            self.format = fill_row
            self.empty = "最近 3 天没有返回永续合约成交"
        else:
            heads = ["操作时间", "操作", "合约", "方向", "均价", "杠杆", "已实现盈亏"]
            widths = [225, 90, 176, 88, 140, 100, 163]
            self.right = range(4, 7)
            self.format = event_row
            self.empty = "本次查询没有公开开平仓记录"
        timestamp = "0000-00-00 00:00:00" + (".000" if kind == "fills" else "")
        grid = self.grid = DataTable(heads, widths, False, samples={7 if kind == "pnl" else 0: timestamp})
        grid.setHorizontalHeaderLabels(heads)
        grid.setEditTriggers(DataTable.NoEditTriggers)
        grid.setSelectionBehavior(DataTable.SelectRows)
        grid.verticalHeader().hide()
        grid.verticalHeader().setDefaultSectionSize(39)
        grid.horizontalHeader().setFixedHeight(35)
        grid.setShowGrid(False)
        grid.setAlternatingRowColors(True)
        for col in self.right:
            grid.horizontalHeaderItem(col).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        body.addWidget(grid, 1)
        self.reset()

    def reset(self, failed=False):
        self.rows = []
        self.stamp.clear()
        self.search.clear()
        self.render()
        self.grid.setEmptyHint("查询失败，请重试" if failed else
                               "选择带单员或粘贴链接，点击「查询仓位」" if self.kind == "activity" else
                               "先在「账户验证」填写凭证，再点击「刷新账户数据」")

    def show_rows(self, rows):
        self.rows = rows
        self.stamp.setText("更新于 " + datetime.now().strftime("%H:%M:%S"))
        self.render()

    def render(self):
        match = self.search.text().strip().casefold()
        rows = [r for r in self.rows if match in (
            r.name + " " + r.code if self.kind == "pnl" else r.instrument).casefold()]
        if self.metrics:
            currency, values = totals(rows)
            for field, value in zip(self.metrics, values):
                field.setText(money(value, currency))
        grid = self.grid
        grid.setRowCount(len(rows))
        if self.rows or self.stamp.text():
            grid.setEmptyHint("没有符合筛选条件的记录" if self.rows else self.empty)
        for i, row in enumerate(rows):
            values = {2: row.total, 3: row.today, 4: row.unrealized} if self.metrics else {6: row.pnl}
            for c, text in enumerate(self.format(row)):
                item = QTableWidgetItem(text)
                if self.metrics and c == 0:
                    item.setData(Qt.UserRole + 102, True)  # Keep the trader's own name in both languages.
                if c in self.right:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if values.get(c):
                    item.setForeground(QColor(CURRENT["POS" if values[c] > 0 else "NEG"]))
                grid.setItem(i, c, item)
        if i18n.get_language() == "en":
            i18n.apply_widget(self)
