"""Compare local OKX replay sizes without touching the active paper session."""
from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QPushButton, QSpinBox,
                               QTableWidgetItem, QVBoxLayout)

import i18n
from core.okx_activity import millis
from core.okx_replay import compare_sizes
from core.okx_review import csv_bytes
from theme_qss import CURRENT
from ui.okx_activity import fmt, local_time, save_csv
from ui.table import DataTable
from ui.widgets import label


def _table(heads, widths):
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


def _fill(table, rows, signed=()):
    table.setRowCount(len(rows))
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            text = value if isinstance(value, str) else fmt(value)
            item = QTableWidgetItem(text)
            item.setToolTip(text)
            if j in signed and value:
                item.setForeground(QColor(CURRENT["POS" if value > 0 else "NEG"]))
            table.setItem(i, j, item)


class SizeComparison(QDialog):
    def __init__(self, parent, history, capital, baseline, source, stamp):
        super().__init__(parent)
        self.en = i18n.get_language() == "en"
        self.history, self.capital, self.baseline = history, capital, baseline
        self.stamp = stamp
        tr = self.word
        self.setWindowTitle(tr("OKX 仓位对比", "OKX size comparison"))
        screen = self.screen().availableGeometry()
        self.resize(min(1060, screen.width()-48), min(710, screen.height()-70))
        body = QVBoxLayout(self)
        body.setContentsMargins(20, 16, 20, 16)
        body.setSpacing(10)
        top = QHBoxLayout()
        body.addLayout(top)
        top.addWidget(label(self.windowTitle(), "h2"))
        top.addStretch()
        info = label(source, "caption")
        info.setTextFormat(Qt.PlainText)
        top.addWidget(info)
        tools = QHBoxLayout()
        body.addLayout(tools)
        tools.addWidget(label(tr(f"本金 {capital:,}  ·  基准单笔 {baseline:,} USDT",
                                 f"Capital {capital:,}  ·  Base entry {baseline:,} USDT"), "caption"))
        tools.addStretch()
        name = tr("自定义单笔", "Custom entry")
        tools.addWidget(label(name, "caption"))
        self.custom = QSpinBox()
        self.custom.setRange(1, capital)
        self.custom.setValue(baseline)
        self.custom.setSuffix(" USDT")
        self.custom.setAccessibleName(name)
        self.custom.setKeyboardTracking(False)
        tools.addWidget(self.custom)
        self.export = QPushButton(tr("导出对比 CSV", "Export comparison CSV"))
        self.export.clicked.connect(self.save)
        tools.addWidget(self.export)
        self.heads = [tr("单笔 USDT", "Entry USDT"), tr("已平盈亏", "Realized P&L"),
                      tr("盈亏差额", "P&L vs base"), tr("余额最大回撤", "Max drawdown"),
                      tr("峰值占用", "Peak reserved"), tr("已模拟", "Filled"),
                      tr("本金不足", "No funds"), tr("资料不全等", "Invalid")]
        self.grid = _table(self.heads, [142, 130, 130, 135, 134, 82, 102, 95])
        body.addWidget(self.grid, 3)
        self.description = label("", "caption")
        self.description.setWordWrap(True)
        body.addWidget(self.description)
        self.details = _table([tr("合约", "Contract"), tr("方向", "Side"),
                               tr("开仓时间", "Entry time"), tr("基准结果", "Base result"),
                               tr("对比结果", "Selected result"), tr("盈亏差 USDT", "P&L Δ USDT")],
                              [158, 75, 188, 183, 183, 134])
        self.details.setEmptyHint(tr("两组模拟参与了相同的交易", "Both sizes took the same trades"))
        body.addWidget(self.details, 2)
        note = label(tr("按全部回放记录独立计算，金额单位为 USDT。下表只列出参与情况改变的交易。"
                        "不含手续费、资金费、滑点及强平。应用后仅更改本次回放。",
                        "Each size uses all replay records. Amounts in USDT. Only changes in participation "
                        "appear below. Excludes fees, funding, slippage and liquidation. Applies to this replay only."),
                     "caption")
        note.setWordWrap(True)
        body.addWidget(note)
        actions = QHBoxLayout()
        body.addLayout(actions)
        actions.addStretch()
        cancel = QPushButton(tr("取消", "Cancel"))
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        self.apply = QPushButton(tr("应用到回放", "Apply to replay"))
        self.apply.setProperty("role", "accent")
        self.apply.clicked.connect(self.accept)
        actions.addWidget(self.apply)
        for button in (self.export, cancel, self.apply):
            button.setAutoDefault(False)
        self.grid.currentCellChanged.connect(self.inspect)
        self.custom.valueChanged.connect(self.refresh)
        self.refresh()

    def word(self, zh, en):
        return en if self.en else zh

    def refresh(self):
        self.cases = compare_sizes(self.history, self.capital, self.baseline, self.custom.value())
        self.summary = []
        for case in self.cases:
            r = case.result
            self.summary.append((case.ticket, r.balance-self.capital, r.balance-self.cases[0].result.balance,
                                 f"{r.drawdown:.2%}", r.peak_used, case.filled, case.insufficient,
                                 len(r.legs)-case.filled-case.insufficient))
        target = next(i for i, case in enumerate(self.cases) if case.ticket == self.custom.value())
        with QSignalBlocker(self.grid):
            _fill(self.grid, self.summary, (1, 2))
            self.grid.item(0, 0).setText(fmt(self.baseline) + self.word(" · 基准", " · Base"))
            self.grid.setCurrentCell(target, 0)
            self.grid.selectRow(target)
        self.inspect(target)

    def inspect(self, index):
        if index < 0:
            self.apply.setEnabled(False)
            return
        case = self.cases[index]
        self.selected_ticket = case.ticket
        self.apply.setEnabled(case.ticket != self.baseline)
        rows = []
        for old, new in case.differences:
            r = old.record
            rows.append((r.instrument, i18n.translate(r.side), local_time(millis(r.open_time)),
                         i18n.translate(old.status), i18n.translate(new.status),
                         (new.change or 0) - (old.change or 0)))
        added, skipped = case.added, case.missed
        changed = case.participation_delta
        shared = self.summary[index][2] - changed
        self.description.setText(self.word(
            f"单笔 {case.ticket:,} USDT  ·  共同交易盈亏差 {shared:+,.4f}  ·  "
            f"新增 {added} 笔，少参与 {skipped} 笔，合计影响 {changed:+,.4f} USDT",
            f"Entry {case.ticket:,} USDT  ·  Shared trades {shared:+,.4f}  ·  "
            f"{added} added and {skipped} missed ({changed:+,.4f} USDT)"))
        _fill(self.details, rows, (5,))

    def save(self):
        headers = self.heads + [self.word("新增笔数", "Added"), self.word("少参与笔数", "Missed"),
                                self.word("共同交易盈亏差 USDT", "Shared trades delta USDT"),
                                self.word("参与变化盈亏差 USDT", "Participation delta USDT"),
                                self.word("本金 USDT", "Capital USDT"),
                                self.word("基准单笔 USDT", "Base entry USDT"),
                                i18n.translate("回放数据查询时间")]
        rows = ((*row, case.added, case.missed, row[2] - case.participation_delta,
                 case.participation_delta, self.capital, self.baseline, self.stamp)
                for row, case in zip(self.summary, self.cases, strict=True))
        save_csv(self, self.export.text(), "size-comparison", csv_bytes(headers, rows))
