"""Separate the leader's public events from private account reports."""
from datetime import datetime
from pathlib import Path
import time

from PySide6.QtCore import QIODevice, QSaveFile, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QFileDialog, QFrame, QMessageBox, QHBoxLayout, QLineEdit, QPushButton, QTableWidgetItem,
                               QVBoxLayout, QWidget)

import i18n
from core.okx_activity import totals
from core.okx_review import PnlHistory, close_stats, csv_bytes, orders, pnl_window
from ui.chart import EquityCurve
from ui.seascape import SeaMargin
from theme_qss import CURRENT, is_starlight
from ui.table import DataTable
from ui.widgets import ComboBox, card, label, repolish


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


def save_csv(parent, caption, kind, content):
    path, _ = QFileDialog.getSaveFileName(
        parent, caption, f"CopyDesk-OKX-{kind}.csv", "CSV (*.csv)")
    if not path:
        return
    if not path.lower().endswith(".csv"):
        path += ".csv"
        if Path(path).exists() and QMessageBox.question(
                parent, caption, i18n.translate("替换现有文件？")) != QMessageBox.Yes:
            return
    output = QSaveFile(path)
    if not (output.open(QIODevice.WriteOnly) and output.write(content) == len(content)
            and output.commit()):
        QMessageBox.warning(parent, caption, i18n.translate("无法保存 CSV 文件。"))


def report_table(heads, widths):
    table = DataTable(heads, widths, False)
    table.setHorizontalHeaderLabels(heads)
    table.setSelectionBehavior(DataTable.SelectRows)
    table.setSelectionMode(DataTable.SingleSelection)
    table.setEditTriggers(DataTable.NoEditTriggers)
    table.verticalHeader().hide()
    table.verticalHeader().setDefaultSectionSize(32)
    table.setShowGrid(False)
    table.setAlternatingRowColors(True)
    return table


def fill_report(table, rows, signed=()):
    table.setRowCount(len(rows))
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            text = value if isinstance(value, str) else fmt(value)
            item = QTableWidgetItem(text)
            item.setToolTip(text)
            if j in signed and value:
                item.setForeground(QColor(CURRENT["POS" if value > 0 else "NEG"]))
            table.setItem(i, j, item)


class ReportBase(QWidget):
    def __init__(self, kind):
        super().__init__()
        self.kind = kind
        self.rows = []
        body = QVBoxLayout(self)
        body.setContentsMargins(0, 4, 0, 0)
        body.setSpacing(12)
        self.actions = actions = QHBoxLayout()
        body.addLayout(actions)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("筛选昵称或带单员代码" if kind == "pnl" else
                                       "合约或订单号" if kind in ("fills", "pending") else "筛选合约")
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
        tools = QHBoxLayout()
        body.addLayout(tools)
        self.tools = tools

    def add_export(self):
        tools = self.tools
        self.hint = label("", "caption")
        self.hint.setTextFormat(Qt.PlainText)
        self.hint.setWordWrap(True)
        tools.addWidget(self.hint, 1)
        self.export = QPushButton("导出 CSV")
        self.export.setToolTip("仅导出当前筛选结果，含时间和金额，省略昵称、带单员代码和订单号。")
        self.export.clicked.connect(self._save_csv)
        tools.addWidget(self.export)

    def add_table(self, heads, widths, timestamp="0000-00-00 00:00:00"):
        kind = self.kind
        date_col = {"pnl": 7, "holdings": 10, "pending": 12}.get(kind, 0)
        grid = self.grid = DataTable(heads, widths, False, samples={date_col: timestamp})
        grid.setHorizontalHeaderLabels(heads)
        if self.kind == "fills":
            grid.horizontalHeader().moveSection(9, 2)
        grid.setEditTriggers(DataTable.NoEditTriggers)
        grid.setSelectionBehavior(DataTable.SelectRows)
        grid.verticalHeader().hide()
        grid.verticalHeader().setDefaultSectionSize(39)
        grid.horizontalHeader().setFixedHeight(35)
        grid.setShowGrid(False)
        grid.setAlternatingRowColors(True)
        for col in self.right:
            grid.horizontalHeaderItem(col).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.layout().addWidget(grid, 1)

    def _save_csv(self):
        if not self.visible_rows:
            return
        # Freeze the selection before opening a nested event loop.
        save_csv(self, self.export.text(), self.kind, self._csv())

    def reset(self, failed=False):
        self.rows = []
        self.received_at = None
        self.failed = failed
        self.stamp.clear()
        self.search.clear()
        self.render()
        self.grid.setEmptyHint("查询失败，请重试" if failed else
                               "选择带单员或粘贴链接，点击「查询仓位」" if self.kind == "activity" else
                               "先在「账户验证」填写凭证，再点击「刷新账户数据」")

    def show_rows(self, rows):
        self.rows = rows
        self.received_at = time.monotonic()
        self.failed = False
        i18n.set_text(self.stamp, "更新于 " + datetime.now().strftime("%H:%M:%S"))
        self.render()


class Report(ReportBase):
    def __init__(self, kind):
        super().__init__(kind)
        body, tools = self.layout(), self.tools
        self.detail = QPushButton({"pnl": "跟单盈亏曲线", "fills": "按订单合并", "activity": "平仓分析"}[kind])
        self.detail.setCheckable(True)
        self.detail.setObjectName("reportToggle")
        self.detail.setProperty("role", "secondary")
        self.detail.toggled.connect(self._style_toggle)
        self.detail.toggled.connect(self.render)
        tools.addWidget(self.detail)
        self.history = PnlHistory()
        if kind == "pnl":
            self.trader = ComboBox()
            self.trader.setProperty("keepNativeLanguage", True)
            self.trader.setMaximumWidth(230)
            self.trader.currentIndexChanged.connect(self._draw_history)
            tools.addWidget(self.trader)
            self.share = QPushButton("分享盈亏")
            self.share.setToolTip("图片含区间变化金额和时间，不含昵称或带单员代码。")
            tools.addWidget(self.share)
        self.add_export()
        self.metrics = []
        if kind == "pnl":
            banner = QFrame()
            banner.setObjectName("seaSummary")
            strip = QHBoxLayout(banner)
            strip.setContentsMargins(0, 0, 0, 0)
            strip.setSpacing(body.spacing())
            body.addWidget(banner)
            for title in ("累计跟单盈亏", "今日盈亏", "浮动盈亏", "占用保证金"):
                box, col = card(13)
                col.addWidget(label(title, "caption"))
                field = label("—", "h1")
                field.setTextFormat(Qt.PlainText)
                col.addWidget(field)
                strip.addWidget(box, 1)
                self.metrics.append(field)
            self.sea_space = SeaMargin()
            strip.addWidget(self.sea_space, 2)
            self.chart = EquityCurve()
            self.chart.setAccessibleName("OKX 累计跟单盈亏曲线")
            self.chart.setMaximumHeight(165)
            body.addWidget(self.chart)
            heads = ["带单员", "币种", "累计盈亏", "今日盈亏", "浮动盈亏", "保证金", "总额度", "开始跟单时间", "带单员代码"]
            widths = [156, 76, 114, 114, 118, 108, 108, 194, 196]
            self.right = range(2, 7)
            self.format = pnl_row
            self.empty = "当前账户没有正在跟随的带单员"
        elif kind == "fills":
            heads = ["成交时间", "合约", "买卖", "持仓方向", "张数", "成交价", "已实现盈亏", "手续费", "订单号", "成交笔数"]
            widths = [225, 166, 72, 98, 84, 120, 148, 144, 212, 92]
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
        self.add_table(heads, widths, timestamp)
        if kind == "activity":
            self.stats_heads = ["合约", "方向", "币种", "平仓笔数", "盈利笔数", "亏损笔数", "持平笔数",
                                "盈亏缺失", "样本胜率", "已实现盈亏"]
            self.analysis = DataTable(self.stats_heads, [154, 74, 85, 87, 88, 86, 86, 110, 103, 140], False)
            self.analysis.setHorizontalHeaderLabels(self.stats_heads)
            self.analysis.setEmptyHint("没有符合筛选条件的平仓记录")
            self.analysis.setEditTriggers(DataTable.NoEditTriggers)
            self.analysis.setSelectionBehavior(DataTable.SelectRows)
            self.analysis.verticalHeader().hide()
            self.analysis.verticalHeader().setDefaultSectionSize(39)
            self.analysis.horizontalHeader().setFixedHeight(35)
            self.analysis.setShowGrid(False)
            self.analysis.setAlternatingRowColors(True)
            self.analysis.cellDoubleClicked.connect(self._inspect_contract)
            body.addWidget(self.analysis, 1)
        self.reset()

    def _inspect_contract(self, index, column):
        if 0 <= index < len(self.stats) and self.stats[index].instrument:
            self.search.setText(self.stats[index].instrument)
            self.detail.setChecked(False)

    def _show_stats(self, rows):
        self.stats = close_stats(rows)
        self.export.setEnabled(bool(self.stats))
        self.analysis.setRowCount(len(self.stats))
        for i, r in enumerate(self.stats):
            rate = "—" if r.win_rate is None else f"{r.win_rate:.1%}"
            cells = (r.instrument or "未公开", r.side, r.currency or "—", r.count, r.wins, r.losses,
                     r.flat, r.missing, rate, fmt(r.total))
            for c, value in enumerate(cells):
                item = QTableWidgetItem(str(value))
                if c == 9 and r.total:
                    item.setForeground(QColor(CURRENT["POS" if r.total > 0 else "NEG"]))
                self.analysis.setItem(i, c, item)
        i18n.set_text(self.hint, "胜率只统计已知盈亏，持平计入分母。双击合约查看播报。")
        if i18n.get_language() == "en":
            i18n.apply_widget(self)

    def _style_toggle(self, checked):
        self.detail.setProperty("role", "accent" if checked else "secondary")
        repolish(self.detail)

    def _draw_history(self):
        index = self.trader.currentIndex()
        row = self.visible_rows[index] if 0 <= index < len(self.visible_rows) else None
        points = self.history.points(row) if row else ()
        show = self.detail.isChecked()
        # Let a small watchlist share the available height with the plot.
        night = is_starlight()
        self.sea_space.setVisible(night)
        self.chart.setMaximumHeight(240 if night else 165)
        plot_weight = 2 if len(self.visible_rows) <= 4 else 1
        self.layout().setStretchFactor(self.chart, plot_weight if night else 0)
        self.layout().setStretchFactor(self.grid, 3 if night else 1)
        self.window_report = pnl_window(points, row.currency) if row else None
        self.share.setVisible(show)
        self.share.setEnabled(self.window_report is not None)
        self.chart.setVisible(show and bool(points))
        self.chart.unit = row.currency if row else ""
        self.chart.set_data([(ts, float(value)) for ts, value in points])
        if not show:
            i18n.set_text(self.hint, "按带单员查看本次刷新期间的累计盈亏变化。")
        elif self.window_report is None:
            i18n.set_text(self.hint, "至少需要两次有效刷新。可开启每 15 秒刷新。")
        else:
            change = money(self.window_report.points[-1][1], row.currency)
            decline = money(self.window_report.decline, row.currency)
            self.hint.setText(f"{i18n.translate('区间变化')}  {change}   ·   "
                              f"{i18n.translate('最大回落')}  {decline}")

    def _csv(self):
        rows = self.visible_rows
        t = i18n.translate
        if self.kind == "pnl":
            heads = ["序号", "币种", "累计盈亏", "今日盈亏", "浮动盈亏", "保证金", "总额度", "开始跟单时间"]
            records = ((i, r.currency, r.total, r.today, r.unrealized, r.margin, r.allocation,
                        local_time(r.since)) for i, r in enumerate(rows, 1))
        elif self.kind == "activity" and self.detail.isChecked():
            heads = self.stats_heads
            records = ((r.instrument, t(r.side), r.currency, r.count, r.wins, r.losses, r.flat, r.missing,
                        None if r.win_rate is None else f"{r.win_rate:.1%}", r.total) for r in self.stats)
        elif self.kind == "activity":
            heads = ["操作时间", "操作", "合约", "方向", "均价", "杠杆", "已实现盈亏", "币种"]
            records = ((local_time(r.time, True), t("开仓" if r.key[0] == "open" else "平仓"),
                        r.instrument, t(r.side), r.price, r.leverage, r.pnl, r.currency) for r in rows)
        else:
            grouped = self.detail.isChecked()
            heads = ["最后成交时间" if grouped else "成交时间", "合约", "买卖", "持仓方向", "张数",
                     "张数加权均价" if grouped else "成交价", "已实现盈亏", "手续费", "币种", "成交笔数"]
            items = (((g.fill, g.count) for g in self.groups) if grouped else ((r, 1) for r in rows))
            records = ((local_time(r.time, True), r.instrument, t(r.side), t(r.position), r.size,
                        r.price, r.pnl, r.fee, r.currency, count) for r, count in items)
        return csv_bytes([t(h) for h in heads], records)

    def reset(self, failed=False):
        self.history.clear()
        super().reset(failed)

    def show_rows(self, rows):
        if self.kind == "pnl":
            self.history.update(rows)
        super().show_rows(rows)

    def render(self):
        match = self.search.text().strip().casefold()
        if self.kind == "fills" and match.startswith("#"):
            rows = [r for r in self.rows if r.order and r.order.casefold() == match[1:]]
        elif self.kind in ("activity", "fills") and match.endswith("-swap"):
            rows = [r for r in self.rows if r.instrument.casefold() == match]
        else:
            rows = [r for r in self.rows if match in (
                r.name + " " + r.code if self.kind == "pnl" else
                r.instrument + " " + r.order if self.kind == "fills" else r.instrument).casefold()]
        self.visible_rows = rows
        self.export.setEnabled(bool(rows))
        grouped = self.kind == "fills" and self.detail.isChecked()
        if self.kind == "fills":
            self.grid.setColumnHidden(9, not grouped)
            for index, caption in ((0, "最后成交时间" if grouped else "成交时间"),
                                   (5, "张数加权均价" if grouped else "成交价")):
                self.grid.horizontalHeaderItem(index).setText(caption)
            i18n.set_text(self.hint, "仅合并已加载的成交，可能只覆盖订单的一部分。" if grouped else
                          "按合约或订单号筛选，手续费单列。")
            self.groups = orders(rows) if grouped else []
            if grouped:
                rows = [g.fill for g in self.groups]
        if self.kind == "activity":
            analysis = self.detail.isChecked()
            self.grid.setVisible(not analysis)
            self.analysis.setVisible(analysis)
            if analysis:
                self.grid.setRowCount(0)
                self._show_stats(rows)
                return
            self.analysis.setRowCount(0)
            self.stats = []
            i18n.set_text(self.hint, "公开播报不代表账户实际成交。")
        if self.metrics:
            selected = self.trader.currentData()
            self.trader.blockSignals(True)
            self.trader.clear()
            for row in rows:
                self.trader.addItem(f"{row.code[-4:]} · {row.name}", row.code)
                self.trader.setItemData(self.trader.count()-1, f"{row.code} · {row.currency}", Qt.ToolTipRole)
            index = self.trader.findData(selected) if selected else -1
            self.trader.setCurrentIndex(index if index >= 0 else (0 if rows else -1))
            self.trader.blockSignals(False)
            self.trader.setVisible(self.detail.isChecked() and bool(rows))
            self._draw_history()
            currency, values = totals(rows)
            for i, (field, value) in enumerate(zip(self.metrics, values)):
                field.setText(money(value, currency))
                tone = ("pos" if value > 0 else "neg") if i < 3 and value else "neutral"
                if field.property("pnlTone") != tone:
                    field.setProperty("pnlTone", tone)
                    repolish(field)
        grid = self.grid
        grid.setRowCount(len(rows))
        if self.rows or self.stamp.text():
            grid.setEmptyHint("没有符合筛选条件的记录" if self.rows else self.empty)
        for i, row in enumerate(rows):
            values = {2: row.total, 3: row.today, 4: row.unrealized} if self.metrics else {6: row.pnl}
            cells = self.format(row)
            if grouped:
                cells += (str(self.groups[i].count),)
            for c, text in enumerate(cells):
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
