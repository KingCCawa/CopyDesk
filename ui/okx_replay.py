"""Local OKX paper sessions, historical replay and account checks."""
import time
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLineEdit, QMessageBox, QPushButton,
                               QSpinBox, QVBoxLayout, QTableWidgetItem)

import i18n
from core.okx_replay import PaperWatch, replay, assess
from core.okx_activity import millis
from core.okx_review import csv_bytes
from theme_qss import CURRENT
from ui.chart import EquityCurve
from ui.okx_activity import fmt, local_time, save_csv
from ui.okx_sizes import SizeComparison
from ui.table import DataTable
from ui.widgets import card, label, CheckBox, ComboBox, repolish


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
        self.source = label(source, "caption")
        self.source.setTextFormat(Qt.PlainText)
        self.source.setTextInteractionFlags(Qt.TextSelectableByMouse)
        line.addWidget(self.source)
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


class PaperDialog(SnapshotDialog):
    def __init__(self, parent, title, source, rows):
        super().__init__(parent, title, source, rows)
        self.capital = self.field("虚拟本金", 1000, 100000000, " USDT")
        self.ticket = self.field("单笔名义金额", 100, self.capital.value(), " USDT")
        self.capital.valueChanged.connect(self.ticket.setMaximum)

    def setup(self, metrics, heads, widths, note):
        super().setup(metrics, heads, widths, note)
        self.filter_line = QHBoxLayout()
        self.body.insertLayout(self.body.indexOf(self.grid), self.filter_line)
        self.contract = QLineEdit()
        self.contract.setClearButtonEnabled(True)
        self.contract.setPlaceholderText(i18n.translate("筛选合约"))
        self.contract.setAccessibleName(self.contract.placeholderText())
        self.filter_line.addWidget(self.contract, 1)
        self.outcome = ComboBox()
        self.outcome.setMinimumWidth(200)
        self.outcome.setAccessibleName("Record status" if self.en else "明细状态")
        options = [("全部记录", "all")]
        if self.kind == "paper-watch":
            options.extend([("模拟持仓", "open"), ("待确认平仓", "missing"), ("估值暂停", "unpriced")])
        options.extend([("模拟平仓", "closed"), ("盈利平仓", "win"), ("亏损平仓", "loss"),
                        ("持平平仓", "flat"), ("跳过的记录", "skipped"), ("可用本金不足", "funds"),
                        ("不支持或资料不全", "invalid")])
        for name, key in options:
            self.outcome.addItem(i18n.translate(name), key)
        self.filter_line.addWidget(self.outcome)
        self.subtotal = label("", "caption")
        self.subtotal.setToolTip("Filters affect rows and their CSV only. The chart and cards cover the full session."
                                 if self.en else "筛选仅影响明细和明细 CSV。图表与上方卡片始终统计全部记录。")
        self.filter_line.addWidget(self.subtotal)
        self.outcome.currentIndexChanged.connect(self.filter_rows)
        self.contract.textChanged.connect(self.filter_rows)
        self.grid.cellDoubleClicked.connect(self.focus_contract)
        self.export.setToolTip("Export filtered records" if self.en else "导出当前筛选的明细")

    def focus_contract(self, index, column):
        if 0 <= index < len(self.records):
            contract = self.records[index][0]
            if contract != "未公开":
                self.contract.setText(contract)
                self.contract.selectAll()
                self.contract.setFocus()

    def draw(self, metrics, records, colors):
        self.unfiltered = metrics, records, colors
        self.filter_rows()

    def filter_rows(self):
        metrics, records, colors = self.unfiltered
        query = self.contract.text().strip().casefold()
        choice = self.outcome.currentData()
        is_watch = self.kind == "paper-watch"
        visible, remapped, realized = [], {}, []
        for i, row in enumerate(records):
            if query:
                name = i18n.translate(row[0]).casefold()
                if query not in name or (query.endswith("-swap") and query != name):
                    continue
            status, change = (row[2], row[4]) if is_watch else (row[3], row[2])
            if change is not None:
                keys = ("closed", "win" if change > 0 else "loss" if change < 0 else "flat")
            elif status == "可用本金不足":
                keys = ("skipped", "funds")
            elif status == "不支持或资料不全":
                keys = ("skipped", "invalid")
            else:
                keys = ("open", "missing" if status == "待确认平仓" else
                        "unpriced" if status == "估值暂停" else "marked")
            if choice != "all" and choice not in keys:
                continue
            if change is not None:
                realized.append(change)
            remapped[i] = len(visible)
            visible.append(row)
        subtotal = fmt(sum(realized)) if realized else "—"
        title = "Realized" if self.en else "已平小计"
        self.subtotal.setText(f"{len(visible)} / {len(records)}   ·   {title} {subtotal} USDT")
        self.grid.setEmptyHint("没有符合筛选条件的记录" if records else
                               "等待新公开仓位" if is_watch else "暂无可回放的公开平仓")
        super().draw(metrics, visible, {(remapped[i], j): value for (i, j), value in colors.items()
                                        if i in remapped})

    def paper_csv(self, headers, rows):
        extras = [i18n.translate("虚拟本金") + " USDT", i18n.translate("单笔名义金额") + " USDT",
                  i18n.translate(self.time_label)]
        params = self.capital.value(), self.ticket.value(), self.reference_time
        return csv_bytes([*headers, *extras], ((*row, *params) for row in rows))

    def save(self):
        if not self.records:
            return
        records = ([i18n.translate(v) if isinstance(v, str) else v for v in row] for row in self.records)
        save_csv(self, self.export.text(), self.kind, self.paper_csv(self.heads, records))


class WatchDialog(PaperDialog):
    kind = "paper-watch"
    time_label = "模拟启动时间"

    @property
    def reference_time(self):
        return local_time(self.page.watch.started, True)

    def __init__(self, page):
        self.page = page
        code = page.watch.code if page.watch else page.public_snapshot[0]
        super().__init__(page, "OKX 持续模拟跟单", code, ())
        self.toggle = QPushButton()
        self.toggle.setAutoDefault(False)
        self.toggle.clicked.connect(self.switch)
        self.tools.addWidget(self.toggle)
        self.setup(["模拟净值 USDT", "浮盈 USDT", "模拟余额 USDT", "可用本金 USDT"],
                   ["合约", "方向", "状态", "浮盈 USDT", "已平盈亏 USDT", "标记价", "开仓均价", "平仓价", "开仓时间", "平仓时间"],
                   [158, 80, 165, 130, 147, 112, 119, 108, 185, 185],
                   ("Newly observed USDT perpetual entries only. Closed P&L excludes fees, funding, slippage and liquidation. "
                    "Editing the trader link pauses tracking. Stop and clear or quit to discard records."
                    if self.en else "只模拟启动后观察到的新开 USDT 永续，按首次公开均价固定金额跟随。仅结算明确平仓，不含费用、资金费、滑点和强平。"
                    "编辑带单员链接会暂停。停止并清空或退出程序才会清除记录。"))
        self.status = label("", "caption")
        self.status.setWordWrap(True)
        self.body.insertWidget(3, self.status)
        self.chart = EquityCurve(empty_hint="等待下一次完整估值")
        self.chart.setMaximumHeight(148)
        self.trend_label = label("", "caption")
        self.trend_label.setWordWrap(True)
        self.curve_export = QPushButton(i18n.translate("导出净值 CSV"))
        self.curve_export.setAutoDefault(False)
        self.curve_export.clicked.connect(self.export_equity)
        trend_line = QHBoxLayout()
        trend_line.addWidget(self.trend_label, 1)
        self.pause = QPushButton()
        self.pause.setAutoDefault(False)
        self.pause.clicked.connect(self.toggle_pause)
        trend_line.addWidget(self.pause)
        trend_line.addWidget(self.curve_export)
        self.body.insertLayout(4, trend_line)
        self.body.insertWidget(5, self.chart)
        self.grid.setEmptyHint("等待新公开仓位")
        self.render()

    def toggle_pause(self):
        self.page.toggle_watch_pause()
        self.render()

    def export_equity(self):
        watch = self.page.watch
        if not watch or not watch.samples:
            return
        fields = ["连续区间", "本机采样时间", "模拟净值 USDT", "模拟余额 USDT", "浮盈 USDT", "可用本金 USDT"]
        rows = ((s.segment, local_time(s.stamp, True), s.equity, s.balance, s.floating, s.available)
                for s in watch.samples)
        save_csv(self, self.curve_export.text(), "paper-equity",
                 self.paper_csv([i18n.translate(f) for f in fields], rows))

    def show_trend(self, watch):
        self.curve_export.setVisible(bool(watch))
        self.trend_label.setVisible(bool(watch))
        points, decline = watch.trend() if watch else ([], None)
        self.chart.setVisible(len(points) >= 2)
        self.chart.set_data([(stamp, float(v)) for stamp, v in points])
        if len(points) < 2:
            self.trend_label.setText(i18n.translate("等待连续两次完整估值，暂停或缺价后重新绘图。"))
            return
        change = points[-1][1] - points[0][1]
        drop = "—" if decline is None else f"{decline:.2%}"
        self.trend_label.setText(f"{i18n.translate('连续区间')} {watch.segment}   ·   "
                                 f"{i18n.translate('区间变化')} {change:+,.4f} USDT   ·   "
                                 f"{i18n.translate('最大回撤')} {drop}")

    def switch(self):
        page = self.page
        if page.watch:
            msg = ("Stop and clear this session? Export the rows first if needed." if self.en
                   else "停止并清空本次模拟记录？如需保留，请先导出。")
            if QMessageBox.question(self, self.windowTitle(), msg, QMessageBox.Yes | QMessageBox.No,
                                    QMessageBox.No) != QMessageBox.Yes:
                return
            page.clear_watch()
            self.contract.clear()
            self.outcome.setCurrentIndex(0)
        elif page.public_snapshot:
            code, _, current = page.public_snapshot
            page.watch = PaperWatch(code, time.time_ns() // 1000000, self.capital.value(),
                                    self.ticket.value(), current, page.history_rows)
            page.watch_timer.start()
            page._watch_tick()
        self.render()

    def render(self):
        watch = self.page.watch
        self.show_trend(watch)
        self.pause.setVisible(bool(watch))
        self.pause.setEnabled(self.page.watch_matches() and
                              (self.page.watch_paused or self.page.watch_timer.isActive()))
        self.pause.setText(i18n.translate("继续模拟跟单" if self.page.watch_paused else "暂停模拟跟单"))
        self.capital.setEnabled(not watch)
        self.ticket.setEnabled(not watch)
        self.toggle.setEnabled(bool(watch or self.page.public_snapshot))
        self.toggle.setText(i18n.translate("停止并清空" if watch else "开始模拟跟单"))
        if not watch:
            self.source.setText(self.page.public_snapshot[0] if self.page.public_snapshot else "")
            self.status.setText(i18n.translate("已有仓位不参与。启动后每 15 秒查询一次公开仓位。"
                                              if self.page.public_snapshot else "请先查询带单员仓位。"))
            self.draw(["—"] * 4, [], {})
            return
        self.capital.setValue(int(watch.capital))
        self.ticket.setValue(int(watch.ticket))
        records, colors = [], {}
        for key, leg in reversed(watch.legs.items()):
            r = leg.record
            floating = watch.floating(key)
            status = "待确认平仓" if key in watch.missing else leg.status
            if key in watch.active and key not in watch.missing and floating is None:
                status = "估值暂停"
            if floating is None and leg.change is None:
                colors[len(records), 2] = "WARN"
            if floating:
                colors[len(records), 3] = "POS" if floating > 0 else "NEG"
            if leg.change:
                colors[len(records), 4] = "POS" if leg.change > 0 else "NEG"
            records.append((r.instrument or "未公开", r.side, status, floating, leg.change, watch.marks.get(key), r.opened,
                            r.price if leg.change is not None else None, local_time(millis(r.open_time)),
                            local_time(millis(r.timestamp)) if leg.change is not None else "—"))
        message = i18n.translate("启动时间") + " " + local_time(watch.started)
        if not self.page.watch_matches():
            message += "   ·   " + i18n.translate("已暂停。复制右上角代码，回到操作播报查询原带单员。")
        elif self.page.watch_paused:
            message += "   ·   " + i18n.translate("模拟跟单已手动暂停，需手动继续。")
        elif not self.page.watch_timer.isActive():
            message += "   ·   " + i18n.translate("请先查询带单员仓位。")
        elif self.page.feed.failed:
            message += "   ·   " + i18n.translate("查询失败，保留原记录等待刷新")
        elif self.page.watch_rebase:
            message += "   ·   " + i18n.translate("等待恢复后的首次有效查询，跳过暂停期间的新仓。")
        elif self.page.public_snapshot:
            message += "   ·   " + i18n.translate("更新于") + self.page.public_snapshot[1].strftime(" %H:%M:%S")
        else:
            message += "   ·   " + i18n.translate("查询失败，保留原记录等待刷新")
        if len(watch.legs) >= watch.LIMIT:
            message += "   ·   " + i18n.translate("已达记录上限，仅继续结算")
        message += f"   ·   {i18n.translate('模拟持仓')} {len(watch.active)}   ·   {i18n.translate('待确认平仓')} {len(watch.missing)}"
        floating, equity = watch.unrealized, watch.equity
        if floating is None and self.page.watch_timer.isActive() and not self.page.watch_rebase:
            message += "   ·   " + i18n.translate("标记价不全，暂停汇总净值")
        self.status.setText(message)
        self.draw([f"{equity:,.2f}" if equity is not None else "—",
                   f"{floating:+,.4f}" if floating is not None else "—",
                   f"{watch.balance:,.2f}", f"{watch.available:,.2f}"], records, colors)


class PaperReplay(PaperDialog):
    kind = "paper-replay"
    time_label = "回放数据查询时间"

    def __init__(self, parent, code, observed, rows):
        self.reference_time = observed.strftime("%Y-%m-%d %H:%M:%S")
        source = f"{code}  ·  {self.reference_time}"
        super().__init__(parent, "OKX 模拟跟单回放", source, rows)
        self.compare = QPushButton("Compare sizes" if self.en else "仓位对比")
        self.compare.clicked.connect(self.compare_sizes)
        self.tools.addWidget(self.compare)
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
        self.capital.valueChanged.connect(self.render)
        self.ticket.valueChanged.connect(self.render)
        self.render()

    def compare_sizes(self):
        dialog = SizeComparison(self, self.rows, self.capital.value(), self.ticket.value(),
                                self.source.text(), self.reference_time)
        if dialog.exec() == QDialog.Accepted:
            self.ticket.setValue(dialog.selected_ticket)
        dialog.deleteLater()

    def render(self):
        result = replay(self.rows, self.capital.value(), self.ticket.value())
        self.compare.setEnabled(bool(result.curve) and self.capital.value() > 1)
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

    def __init__(self, parent):
        super().__init__(parent, "OKX 风控中心", "", parent.holdings.rows)
        self.page = parent
        self.book = parent.holdings
        self.failed = False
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
        line = QHBoxLayout()
        self.body.insertLayout(3, line)
        self.freshness = label("", "caption")
        self.freshness.setWordWrap(True)
        line.addWidget(self.freshness, 1)
        self.refresh = QPushButton(i18n.translate("刷新账户数据"))
        self.refresh.setAutoDefault(False)
        self.refresh.clicked.connect(self.request_update)
        line.addWidget(self.refresh)
        QShortcut(QKeySequence("F5"), self, activated=self.request_update)
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.update_status)
        self.clock.start(1000)
        self.book.snapshot_changed.connect(self.receive)
        self.distance.valueChanged.connect(self.render)
        self.weight.valueChanged.connect(self.render)
        self.only.toggled.connect(self.render)
        self.receive(False)

    def request_update(self):
        if self.page.pages.currentWidget() is self.book and not self.page.busy:
            self.book.refresh.click()
        self.update_status()

    def save(self):
        if not self.book.observed or not self.records:
            return
        headers = (["Environment", "Local sample time", "Gap limit %", "Weight limit %"] if self.en
                   else ["环境", "本机采样时间", "强平距离阈值 %", "合约占比阈值 %"])
        snapshot = (self.page.mode.currentText(), self.book.observed.strftime("%Y-%m-%d %H:%M:%S"),
                    self.distance.value(), self.weight.value())
        rows = ((*snapshot, *(i18n.translate(v) if isinstance(v, str) else v for v in row))
                for row in self.records)
        save_csv(self, self.export.text(), self.kind, csv_bytes(headers + self.heads, rows))

    def receive(self, failed):
        self.failed = failed
        self.rows = tuple(self.book.rows)
        if self.book.observed is None and not failed:
            self.draw(["—"] * 4, [], {})
            self.reject()
            return
        self.source.setText(self.page.mode.currentText() + (
            f"  ·  {self.book.observed:%Y-%m-%d %H:%M:%S}" if self.book.observed else ""))
        self.update_status()
        self.render()

    def update_status(self):
        busy = bool(self.page.busy)
        self.refresh.setEnabled(not busy and self.page.pages.currentWidget() is self.book)
        age = int(time.monotonic() - self.book.received_at) if self.book.received_at is not None else None
        stale = age is None or age >= 45
        if busy:
            message = i18n.translate("正在请求 OKX…")
        elif self.failed:
            message = ("Refresh failed. Figures cleared. Press F5 to retry." if self.en else
                       "刷新失败，已清空旧数据。按 F5 重试。")
        else:
            message = i18n.translate("每 15 秒刷新") if self.book.auto.isChecked() else (
                "Manual refresh" if self.en else "手动刷新")
        if age is not None:
            message += f"  ·  {age}s since update" if self.en else f"  ·  {age} 秒前更新"
            if stale:
                message += "  ·  " + i18n.translate("数据过期")
        self.freshness.setText(message)
        state = "danger" if stale else ""
        if self.freshness.property("state") != state:
            self.freshness.setProperty("state", state)
            repolish(self.freshness)

    def render(self):
        if self.failed:
            self.grid.setEmptyHint("查询失败，请重试")
            self.draw(["—"] * 4, [], {})
            return
        self.grid.setEmptyHint("没有符合筛选条件的记录" if self.rows else "当前没有永续合约持仓")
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
