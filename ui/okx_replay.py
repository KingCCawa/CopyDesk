"""Frozen OKX snapshots. No exchange client or account settings in either view."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QDialog, QHBoxLayout, QPushButton, QSpinBox, QVBoxLayout, QTableWidgetItem

import i18n
from core.okx_replay import replay, assess
from core.okx_activity import millis
from core.okx_review import csv_bytes
from theme_qss import CURRENT
from ui.chart import EquityCurve
from ui.okx_activity import fmt, local_time, save_csv
from ui.table import DataTable
from ui.widgets import card, label, CheckBox


class SnapshotDialog(QDialog):
    def __init__(self, parent, title, source, rows):
        super().__init__(parent)
        self.en = i18n.get_language() == "en"
        self.rows = tuple(rows)
        self.setWindowTitle(i18n.translate(title))
        screen = self.screen().availableGeometry()
        self.resize(min(1120, screen.width()-60), min(680, screen.height()-90))
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(20, 18, 20, 16)
        self.body.setSpacing(12)
        line = QHBoxLayout()
        self.body.addLayout(line)
        line.addWidget(label(self.windowTitle(), "h2"))
        line.addStretch()
        line.addWidget(label(source, "caption"))
        self.tools = QHBoxLayout()
        self.body.addLayout(self.tools)

    def field(self, title, value, maximum, suffix):
        control = QSpinBox()
        control.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        control.setKeyboardTracking(False)
        control.setRange(1, maximum)
        control.setValue(value)
        control.setSuffix(suffix)
        control.setMinimumWidth(132 if "USDT" in suffix else 84)
        control.setAccessibleName(i18n.translate(title))
        self.tools.addWidget(label(i18n.translate(title), "caption"))
        self.tools.addWidget(control)
        return control

    def setup(self, metrics, heads, widths, note):
        self.tools.addStretch()
        self.export = QPushButton(i18n.translate("导出 CSV"))
        self.export.clicked.connect(self.save)
        self.tools.addWidget(self.export)
        strip = QHBoxLayout()
        self.body.addLayout(strip)
        self.metrics = []
        for name in metrics:
            box, column = card(13)
            column.addWidget(label(i18n.translate(name), "caption"))
            field = label("—", "h1")
            column.addWidget(field)
            strip.addWidget(box, 1)
            self.metrics.append(field)
        self.heads = [i18n.translate(h) for h in heads]
        grid = self.grid = DataTable(self.heads, widths, False)
        grid.setHorizontalHeaderLabels(self.heads)
        grid.setSelectionBehavior(DataTable.SelectRows)
        grid.setEditTriggers(DataTable.NoEditTriggers)
        grid.setAlternatingRowColors(True)
        grid.setShowGrid(False)
        grid.setWordWrap(False)
        grid.verticalHeader().hide()
        grid.verticalHeader().setDefaultSectionSize(36)
        grid.horizontalHeader().setFixedHeight(34)
        self.body.addWidget(grid, 1)
        notice = label(note, "caption")
        notice.setWordWrap(True)
        self.body.addWidget(notice)

    def draw(self, metrics, records, colors):
        for field, value in zip(self.metrics, metrics):
            field.setText(str(value))
        self.records = records
        self.export.setEnabled(bool(records))
        self.grid.setRowCount(len(records))
        for i, row in enumerate(records):
            for j, value in enumerate(row):
                text = i18n.translate(value) if isinstance(value, str) else fmt(value)
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                if (i, j) in colors:
                    item.setForeground(QColor(CURRENT[colors[i, j]]))
                self.grid.setItem(i, j, item)

    def save(self):
        records = ([i18n.translate(v) if isinstance(v, str) else v for v in row] for row in self.records)
        save_csv(self, self.export.text(), self.kind, csv_bytes(self.heads, records))


class PaperReplay(SnapshotDialog):
    kind = "paper-replay"

    def __init__(self, parent, source, rows):
        super().__init__(parent, "OKX 模拟跟单回放", source, rows)
        self.capital = self.field("虚拟本金", 1000, 100000000, " USDT")
        self.ticket = self.field("单笔名义金额", 100, self.capital.value(), " USDT")
        self.setup(["模拟余额 USDT", "已平盈亏 USDT", "余额最大回撤", "已模拟 / 跳过"],
                   ["合约", "方向", "盈亏 USDT", "回放结果", "余额 USDT", "平仓时间", "开仓均价", "平仓价", "开仓时间"],
                   [148, 64, 115, 176, 132, 182, 105, 105, 182],
                   ("Up to 100 public USDT perpetual closes. Fixed notional at reported prices. "
                    "Overlapping entries reserve funds. Excludes open positions, fees, funding, slippage and liquidation."
                    if self.en else "最近最多 100 条公开平仓，仅回放 USDT 永续。按公开均价固定金额模拟，重叠仓位占用本金。"
                    "不含未平仓、手续费、资金费、滑点及强平，不会提交订单。"))
        self.chart = EquityCurve(stepped=True, empty_hint="暂无可回放的公开平仓")
        self.chart.setMaximumHeight(156)
        self.body.insertWidget(3, self.chart)
        self.capital.valueChanged.connect(self.ticket.setMaximum)
        self.capital.valueChanged.connect(self.render)
        self.ticket.valueChanged.connect(self.render)
        self.render()

    def render(self):
        result = replay(self.rows, self.capital.value(), self.ticket.value())
        self.chart.set_data([(t / 1000, float(v)) for t, v in result.curve])
        records, colors = [], {}
        count = 0
        for i, leg in enumerate(result.legs):
            r = leg.record
            records.append((r.instrument or "未公开", r.side, leg.change, leg.status, leg.balance,
                            local_time(millis(r.timestamp)), r.opened, r.price, local_time(millis(r.open_time))))
            if leg.change is None:
                colors[i, 3] = "WARN"
            else:
                count += 1
                if leg.change:
                    colors[i, 2] = "POS" if leg.change > 0 else "NEG"
        self.draw([f"{result.balance:,.2f}" if count else "—", f"{result.balance-self.capital.value():+,.4f}" if count else "—",
                   f"{result.drawdown:.2%}" if count else "—", f"{count} / {len(records)-count}"], records, colors)


class RiskCenter(SnapshotDialog):
    kind = "risk"

    def __init__(self, parent, source, rows):
        super().__init__(parent, "OKX 风控中心", source, rows)
        self.distance = self.field("强平距离 ≤", 10, 100, "%")
        self.weight = self.field("合约占比 ≥", 50, 100, "%")
        self.only = CheckBox(i18n.translate("仅提示项"))
        self.tools.addWidget(self.only)
        self.setup(["持仓笔数", "接近强平线", "集中合约数", "数据不全"],
                   ["合约", "方向", "检查结果", "强平距离 %", "合约占比 %", "标记价", "预估强平价", "名义价值 USD"],
                   [155, 72, 237, 118, 116, 110, 127, 135],
                   ("Read-only snapshot of all positions. Gap is relative to mark price. Contract weight combines both sides "
                    "by gross USD notional. Local thresholds only. No alerts, orders or automatic protection."
                    if self.en else "全账户持仓快照。强平距离以标记价为基准，合约占比按多空名义价值绝对值合计。"
                    "阈值只用于本次查看，不发送通知、不下单、不自动止损。"))
        self.grid.setEmptyHint("没有符合筛选条件的记录")
        self.distance.valueChanged.connect(self.render)
        self.weight.valueChanged.connect(self.render)
        self.only.toggled.connect(self.render)
        self.render()

    def render(self):
        checked = assess(self.rows, self.distance.value(), self.weight.value())
        records, colors = [], {}
        incomplete = 0
        for line in checked:
            r = line.holding
            reasons = []
            if line.near:
                reasons.append("接近强平线")
            if line.concentrated:
                reasons.append("合约集中")
            if line.distance is None or line.weight is None:
                incomplete += 1
                reasons.append("数据不全")
            if reasons:
                colors[len(records), 2] = "WARN"
            elif self.only.isChecked():
                continue
            status = " · ".join(i18n.translate(t) for t in reasons or ["未触发阈值"])
            records.append((r.instrument, r.side, status, line.distance, line.weight, r.mark, r.liquidation, r.notional))
        self.draw([len(checked), sum(x.near for x in checked),
                   len({x.holding.instrument for x in checked if x.concentrated}), incomplete], records, colors)
