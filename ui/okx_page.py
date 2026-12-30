"""Embedded OKX workspace, with one outstanding network operation at a time."""
import threading
import time
from datetime import datetime

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor
from theme_qss import CURRENT
from PySide6.QtWidgets import (QGridLayout, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QMessageBox, QPushButton, QTabWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

import i18n
from ui.navigation import Navigation
from ui.table import DataTable
from ui.okx_activity import Report, fmt
from ui.okx_account import AccountBook, PositionComparison
from core.okx_account import holdings, pending
from core.okx_activity import activity, fills, relationships
from ui.okx_plan import CopyForm, describe, limit_summary
from ui.widgets import ComboBox, card, label, repolish, scroll_host

from network.okx import OkxClient, Credentials, OkxError
from core.okx import (LeadMonitor, Plan, account_status, amendment, change_copy, lead_code,
                      number, one, ranked)
from core.okx_profile import observed_increases


def _new_rows(previous, rows):
    """First refresh establishes a baseline. Tolerate a temporarily incomplete response."""
    fresh = [] if previous is None else [r for r in rows if r.key not in previous]
    keys = dict.fromkeys(r.key for r in rows)
    keys.update(previous or {})
    return dict.fromkeys(list(keys)[:600]), fresh


def local_time(value):
    try:
        return datetime.fromtimestamp(int(value) / 1000).strftime("%m-%d %H:%M:%S")
    except (OSError, ValueError, TypeError, OverflowError):
        return "—"


def plain(text):
    lab = QLabel(text)
    lab.setWordWrap(True)
    lab.setTextFormat(Qt.PlainText)
    lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lab


def button(text, callback):
    item = QPushButton(text)
    item.setAutoDefault(False)
    item.clicked.connect(callback)
    return item


def table(history):
    titles = ["合约", "方向", "张数", "币数", "开仓均价", "平仓价" if history else "标记价",
              "名义 USDT", "已实现" if history else "浮盈", "平仓时间" if history else "开仓时间"]
    grid = DataTable(titles, [144, 53, 82, 82, 108, 108, 114, 110, 144], False, samples={8: "00-00 00:00:00"})
    grid.setHorizontalHeaderLabels(titles)
    grid.setEmptyHint("选择带单员或粘贴链接，点击「查询仓位」")
    grid.setEditTriggers(DataTable.NoEditTriggers)
    grid.setSelectionBehavior(DataTable.SelectRows)
    grid.verticalHeader().hide()
    grid.verticalHeader().setDefaultSectionSize(38)
    grid.horizontalHeader().setFixedHeight(35)
    grid.setShowGrid(False)
    grid.setMouseTracking(True)
    for col in range(len(titles)):
        align = Qt.AlignRight if col in range(2, 8) else Qt.AlignLeft
        grid.horizontalHeaderItem(col).setTextAlignment(align | Qt.AlignVCenter)
    return grid


def display(grid, rows):
    grid.setRowCount(len(rows))
    for idx, row in enumerate(rows):
        cells = (row.instrument or "未公开", row.side, fmt(row.contracts), fmt(row.units),
                 fmt(row.opened), fmt(row.price), fmt(row.notional),
                 f"{fmt(row.pnl)} {row.currency}" if row.pnl is not None else "—",
                 local_time(row.timestamp))
        for col, text in enumerate(cells):
            cell = QTableWidgetItem(text)
            if col == 7 and row.pnl:
                cell.setData(Qt.UserRole, "POS" if row.pnl > 0 else "NEG")
                cell.setForeground(QColor(CURRENT[cell.data(Qt.UserRole)]))
            cell.setToolTip(str(row.ref))
            if col in range(2, 8):
                cell.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            grid.setItem(idx, col, cell)


class OkxPage(QWidget):
    completed = Signal(str, object, str)
    VERIFY_SECONDS = 60

    def __init__(self, parent):
        super().__init__(parent)
        self.app = parent
        self._seen = None
        self.monitor = LeadMonitor()
        self.public_snapshot = None
        self.busy = ""
        self._revision = 0
        self._pending = None
        self._closed = False
        self._write_cancel = None
        self.verified = None
        self.completed.connect(self._finish, Qt.QueuedConnection)
        self.timer = QTimer(self)
        self.timer.setInterval(15000)
        self.timer.timeout.connect(self._public_tick)
        self.account_timer = QTimer(self)
        self.account_timer.setInterval(15000)
        self.account_timer.timeout.connect(self._account_tick)
        self._last_fills = None
        body = QHBoxLayout(self)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.pages = QTabWidget()
        self.pages.setObjectName("workspace")
        self.pages.setDocumentMode(True)
        self.pages.tabBar().hide()
        work = QWidget()
        root = QVBoxLayout(work)
        root.setContentsMargins(20, 16, 20, 18)
        root.setSpacing(12)
        title = self.header = QHBoxLayout()
        self.heading = label("当前带单", "pageTitle")
        title.addWidget(self.heading)
        title.addSpacing(12)
        self.summary = plain("浏览公开带单员，无需 API Key")
        self.summary.setProperty("role", "caption")
        title.addWidget(self.summary, 1)
        root.addLayout(title)
        self.controls = QWidget()
        top = QHBoxLayout(self.controls)
        top.setContentsMargins(0, 0, 0, 0)
        self.ranks = ComboBox()
        self.ranks.setMinimumWidth(170)
        self.ranks.setMaximumWidth(260)
        self.ranks.view().setMinimumWidth(410)
        self.ranks.addItem("选择带单员")
        self.ranks.activated.connect(self._select)
        self.code = QLineEdit()
        self.code.setPlaceholderText("粘贴 OKX 带单链接或 uniqueCode")
        self.code.setClearButtonEnabled(True)
        self.code.textChanged.connect(self._new_code)
        self.code.returnPressed.connect(self.refresh)
        self.auto = QPushButton("每 15 秒刷新")
        self.auto.setAutoDefault(False)
        self.auto.setCheckable(True)
        self.auto.toggled.connect(self._toggle)
        top.addWidget(button("获取榜单", self.load_ranks))
        top.addWidget(self.ranks)
        top.addWidget(self.code, 1)
        query = button("查询仓位", self.refresh)
        query.setProperty("role", "accent")
        top.addWidget(query)
        top.addWidget(self.auto)
        root.addWidget(self.controls)
        self.metrics = []
        self.market_metrics = QWidget()
        layout = QHBoxLayout(self.market_metrics)
        layout.setContentsMargins(0, 0, 0, 0)
        for heading in ("30 天胜率", "当前仓位", "信息不完整", "已平仓样本"):
            box, col = card(13)
            col.addWidget(label(heading, "caption"))
            col.addSpacing(4)
            metric = label("—", "h1")
            col.addWidget(metric)
            layout.addWidget(box, 1)
            self.metrics.append(metric)
        root.addWidget(self.market_metrics)
        self.current = table(False)
        self.history = table(True)
        self.pages.addTab(self.current, "当前带单")
        self.pages.addTab(self.history, "历史平仓")
        account_area, self.account = scroll_host()
        self.pages.addTab(account_area, "OKX 官方跟单")
        self.pnl = Report("pnl")
        self.pnl.share.clicked.connect(self._share_pnl)
        self.feed = Report("activity")
        self.increases = ()
        self.profile_button = button("交易员画像", self._show_profile)
        self.profile_button.setEnabled(False)
        self.feed.actions.addWidget(self.profile_button)
        self.replay_button = button("模拟跟单回放", self._replay)
        self.feed.tools.insertWidget(1, self.replay_button)
        self.watch = self.watch_dialog = None
        self.watch_paused = False
        self.watch_rebase = False
        self.watch_button = button("持续模拟跟单", self._show_watch)
        self.feed.tools.insertWidget(1, self.watch_button)
        self.watch_timer = QTimer(self)
        self.watch_timer.setInterval(15000)
        self.watch_timer.timeout.connect(self._watch_tick)
        self.history_rows = ()
        self.fills = Report("fills")
        self.pages.addTab(self.pnl, "跟单盈亏")
        self.pages.addTab(self.feed, "操作播报")
        self.pages.addTab(self.fills, "账户成交")
        self.holdings = AccountBook("holdings")
        self.pending = AccountBook("pending")
        self.pages.addTab(self.holdings, "账户持仓")
        self.pages.addTab(self.pending, "未成交挂单")
        self.holdings.open_fills.connect(self._related_fills)
        self.holdings.compare.clicked.connect(self._compare)
        self.risk_button = button("风控中心", self._risk)
        self.holdings.tools.insertWidget(3, self.risk_button)
        self.pending.open_fills.connect(self._related_fills)
        self.readers = {"pnl": relationships, "fills": fills, "holdings": holdings, "pending": pending}
        self.reports = {report.kind: report for report in (self.pnl, self.fills, self.holdings, self.pending)}
        self.private = {self.pages.indexOf(r): r for r in self.reports.values()}
        for report in self.private.values():
            report.settings.clicked.connect(lambda: self.pages.setCurrentIndex(2))
            report.refresh.clicked.connect(self.refresh)
            report.auto.toggled.connect(self._account_toggle)
        self.navigation = Navigation(
            self.pages, symbols=("positions", "trades", "settings", "equity", "pulse", "trades", "positions", "orders"),
            sections=(("公开查询", (0, 4, 1)), ("我的账户", (3, 6, 7, 5, 2))))
        body.addWidget(self.navigation)
        body.addWidget(work, 1)
        self.pages.currentChanged.connect(self._tab_changed)
        self._account_form()
        root.addWidget(self.pages, 1)
        self.notice = plain("公开仓位可能隐藏或延迟。币数和名义金额仅换算标准 USDT 线性永续。")
        self.notice.setProperty("role", "caption")
        root.addWidget(self.notice)
        self.status = plain("退出程序会停止刷新，已开启的 OKX 官方跟单将继续。")
        footer = QHBoxLayout()
        footer.addWidget(self.status, 1)
        self.freshness = label("", "caption")
        self.freshness.setProperty("keepNativeLanguage", True)
        footer.addWidget(self.freshness)
        root.addLayout(footer)
        self.freshness_timer = QTimer(self)
        self.freshness_timer.setInterval(1000)
        self.freshness_timer.timeout.connect(self._show_freshness)

    def _show_freshness(self):
        index = self.pages.currentIndex()
        report = self.private.get(index) if self.is_account_page() else self.feed
        age = None
        if report is not None and report.received_at is not None:
            age = max(0, int(time.monotonic() - report.received_at))
        en = i18n.get_language() == "en"
        failed = report is not None and report.failed
        stale = age is not None and age >= 45
        if age is None:
            message = i18n.translate("查询失败，请重试") if failed else ""
        else:
            prefix = i18n.translate("上次结果" if failed else "数据过期" if stale else "本页数据")
            amount, unit = ((age, "s" if en else "秒") if age < 60 else
                            (age // 60, "min" if en else "分钟") if age < 3600 else
                            (age // 3600, "h" if en else "小时"))
            elapsed = f"{amount} {unit} ago" if en else f"{amount} {unit}前"
            message = f"{prefix}  ·  {elapsed}"
        self.freshness.setText(message)
        state = "danger" if failed or stale else ""
        if self.freshness.property("state") != state:
            self.freshness.setProperty("state", state)
            repolish(self.freshness)

    def showEvent(self, event):
        super().showEvent(event)
        self._show_freshness()
        self.freshness_timer.start()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.navigation.adapt(self.width())

    def _account_form(self):
        columns = QHBoxLayout(self.account)
        columns.setContentsMargins(0, 6, 4, 0)
        columns.setSpacing(12)
        left, access = card(18)
        right, setup = card(18)
        columns.addWidget(left, 1)
        columns.addWidget(right, 1)
        access.setSpacing(10)
        setup.setSpacing(10)
        access.addWidget(label("账户验证", "h2"))
        self.mode = ComboBox()
        self.mode.addItem("OKX 模拟环境", "demo")
        self.mode.addItem("OKX 实盘 · 真实资金", "live")
        self.mode.currentIndexChanged.connect(self._environment)
        access.addWidget(self.mode)
        grid = QGridLayout()
        grid.setSpacing(10)
        access.addLayout(grid)
        self.tokens = []
        for row, name in enumerate(("API Key", "Secret", "Passphrase")):
            field = QLineEdit()
            field.setEchoMode(QLineEdit.Password)
            field.textChanged.connect(self._credentials_changed)
            self.tokens.append(field)
            grid.addWidget(label(name, "caption"), row, 0)
            grid.addWidget(field, row, 1)
        actions = QHBoxLayout()
        actions.addWidget(button("核对跟单状态", self.check), 1)
        actions.addWidget(button("清空凭证", self._clear_credentials))
        access.addLayout(actions)
        self.state = plain("")
        access.addWidget(self.state)
        access.addStretch()
        tip = plain("切换平台保留输入，退出程序清空凭证。模拟环境是否支持跟单以 OKX 返回为准。")
        tip.setProperty("role", "help")
        access.addWidget(tip)
        self.limit_hint = plain("")
        access.addWidget(self.limit_hint)
        self.load_current = button("载入现有设置", self._load_current)
        access.addWidget(self.load_current)
        self.stop = button("停止跟单并保留仓位", lambda: self.submit(False))
        access.addWidget(self.stop)
        self._loaded = None
        self._amending = False
        setup.addWidget(label("跟单设置", "h2"))
        self.form = CopyForm()
        self.instruments = self.form.instruments
        self.amounts = [self.form.fixed, self.form.total, self.form.stop]
        setup.addWidget(self.form)
        self.start = button("检查并启动跟单", lambda: self.submit(True))
        self.start.setProperty("role", "accent")
        setup.addWidget(self.start)
        self.amend = button("检查并修改跟单", lambda: self.submit(True, amend=True))
        self.amend.setProperty("role", "accent")
        setup.addWidget(self.amend)
        setup.addStretch()
        note = plain("总额度不代表最大亏损。停止后须自行管理已有仓位。")
        note.setProperty("role", "help")
        setup.addWidget(note)
        self._invalidate()

    def recolor_public(self):
        for grid in (self.current, self.history):
            for i in range(grid.rowCount()):
                item = grid.item(i, 7)
                if item and item.data(Qt.UserRole) in ("POS", "NEG"):
                    item.setForeground(QColor(CURRENT[item.data(Qt.UserRole)]))

    def localize(self):
        self._show_freshness()
        self.form.sync()
        if self.verified:
            _, settings, limits = self.verified
            self.limit_hint.setText(limit_summary(limits))
            if self.pages.currentIndex() == 2:
                i18n.set_text(self.summary, lead_code(self.code.text()) + "   ·   " + self.mode.currentText())
            t = i18n.translate
            if settings:
                i18n.set_text(self.state, f"{t('跟单中')} · {t('总额度')} {settings.get('copyTotalAmt', '—')} USDT"
                                   f" · {t('总止损')} {settings.get('slTotalAmt') or '—'} USDT")
            else:
                i18n.set_text(self.state, "未跟单")

    def _load_current(self):
        if not self.verified or not self.verified[1]:
            return
        _, settings, limits = self.verified
        try:
            current = Plan.from_settings(lead_code(self.code.text()), settings)
            current.payload(limits, existing=True)
            self.form.load(current)
        except (KeyError, ValueError, TypeError, AttributeError):
            self.amend.setEnabled(False)
            i18n.set_text(self.status, "当前设置不完整或不受支持，请在 OKX 修改。")
            return
        self._loaded = settings
        self.amend.setEnabled(True)
        if not current.stop:
            i18n.set_text(self.status, "当前未设置总止损，请填写后再提交。")
            self.form.stop.setFocus()

    def _invalidate(self, *_):
        self._revision += 1
        if self._write_cancel is not None:
            self._write_cancel.set()
        self.verified = None
        self.start.setEnabled(False)
        self.stop.setEnabled(False)
        self.amend.setEnabled(False)
        self.amend.hide()
        self.start.show()
        self.load_current.hide()
        self.limit_hint.clear()
        i18n.set_text(self.state, "请先核对当前带单员的跟单状态")

    def _clear_reports(self):
        for report in self.private.values():
            report.auto.setChecked(False)
            report.reset()
        self._last_fills = None
        self._show_freshness()

    def _credentials_changed(self):
        self._clear_reports()
        if self._loaded is not None:
            self.form.clear()
        self._loaded = None
        self._invalidate()

    def _clear_credentials(self):
        self._clear_reports()
        for field in self.tokens:
            field.clear()
        self._invalidate()
        i18n.set_text(self.status, "凭证已清空，交易所跟单关系未变更")

    def _environment(self, *_):
        self._clear_reports()
        self._notice()
        i18n.set_text(self.summary, "切换环境后请重新验证")
        self.form.clear()
        self._loaded = None
        for field in self.tokens:
            field.clear()
        self._invalidate()

    def _new_code(self, *_):
        if self.watch:
            self.watch_timer.stop()
            self.watch.interrupt()
            i18n.set_text(self.watch_button, "模拟跟单已暂停")
        self.public_snapshot = None
        self.history_rows = ()
        self.increases = ()
        self.profile_button.setEnabled(False)
        self.feed.reset()
        self._show_freshness()
        self.auto.setChecked(False)
        self._invalidate()
        self.ranks.setCurrentIndex(0)
        for t in (self.current, self.history):
            t.setEmptyHint("点击「查询仓位」获取当前带单员的数据")
        self.form.clear()
        self._loaded = None
        for t in (self.current, self.history):
            t.setRowCount(0)
        self._seen = None
        for field in self.metrics:
            field.setText("—")
        i18n.set_text(self.summary, "请选择带单员并核对账户" if self.pages.currentIndex() == 2 else "等待查询")
        i18n.set_text(self.status, "模拟跟单已手动暂停，需手动继续。" if self.watch_paused else
                      "模拟记录已保留。重新查询原带单员即可恢复。" if self.watch else "尚未更改交易所跟单关系")

    def _select(self, index):
        code = self.ranks.itemData(index)
        if code:
            self.code.setText(code)
            self.ranks.setCurrentIndex(index)
            self.refresh()

    def is_account_page(self):
        return self.pages.currentIndex() == 2 or self.pages.currentIndex() in self.private

    def _compare(self):
        if not self.public_snapshot or not self.holdings.observed:
            help_text = ("先在「当前带单」查询带单员仓位，再刷新账户持仓。" if not self.public_snapshot
                         else "请先刷新账户持仓。")
            QMessageBox.information(self, i18n.translate("仓位对照"), i18n.translate(help_text))
            return
        dialog = PositionComparison(self, self.public_snapshot, self.holdings, self.mode.currentText())
        dialog.exec()
        dialog.deleteLater()

    def clear_watch(self):
        self.watch_timer.stop()
        self.watch = None
        self.watch_paused = self.watch_rebase = False
        i18n.set_text(self.watch_button, "持续模拟跟单")

    def watch_matches(self):
        try:
            return bool(self.watch and lead_code(self.code.text()) == self.watch.code)
        except ValueError:
            return False

    def toggle_watch_pause(self):
        if not self.watch:
            return
        if not self.watch_paused:
            self.watch_paused = self.watch_rebase = True
            self.watch_timer.stop()
            self.watch.interrupt()
            i18n.set_text(self.watch_button, "模拟跟单已暂停")
        elif self.watch_matches() and not self.is_account_page():
            self.watch_paused = False
            self.watch_timer.start()
            self._watch_tick()

    def _watch_tick(self):
        if not self.watch or not self.watch_timer.isActive():
            return
        i18n.set_text(self.watch_button, "查看模拟跟单")
        if (self.pages.currentIndex() in (0, 1, 4) and not self.timer.isActive()
                and not self.busy and not self._closed):
            self.refresh()

    def _show_watch(self):
        from ui.okx_replay import WatchDialog
        if not self.watch and not self.public_snapshot:
            QMessageBox.information(self, self.watch_button.text(), i18n.translate("请先查询带单员仓位。"))
            return
        dialog = self.watch_dialog = WatchDialog(self)
        try:
            dialog.exec()
        finally:
            self.watch_dialog = None
            dialog.deleteLater()

    def _show_profile(self):
        from ui.okx_profile import TraderProfile
        if not self.public_snapshot:
            return
        code, observed, _ = self.public_snapshot
        dialog = TraderProfile(self, code, observed, self.history_rows, self.increases)
        dialog.exec()
        dialog.deleteLater()

    def _replay(self):
        from ui.okx_replay import PaperReplay
        if self.public_snapshot is None or not self.history_rows:
            QMessageBox.information(self, self.replay_button.text(),
                                    i18n.translate("请先查询带单员，需要至少一条公开平仓记录。"))
            return
        code, observed, _ = self.public_snapshot
        dialog = PaperReplay(self, code, observed, self.history_rows)
        dialog.exec()
        dialog.deleteLater()

    def _risk(self):
        from ui.okx_replay import RiskCenter
        if not self.holdings.observed:
            QMessageBox.information(self, self.risk_button.text(), i18n.translate("请先刷新账户持仓。"))
            return
        dialog = RiskCenter(self)
        dialog.exec()
        dialog.deleteLater()

    def _share_pnl(self):
        from ui.live_poster import show_okx_poster
        if self.pnl.window_report is not None:
            show_okx_poster(self, self.pnl.window_report, self.mode.currentData(), i18n.get_language() == "en")

    def _related_fills(self, query):
        self.pages.setCurrentWidget(self.fills)
        self.fills.detail.setChecked(False)
        self.fills.search.setText(query)
        i18n.set_text(self.status, "仅筛选已加载的成交。按 F5 更新，未匹配不代表没有成交。")

    def _tab_changed(self, index):
        titles = self.pages.property("_i18n_src_tab")
        self.heading.setText(titles[index] if titles else self.pages.tabText(index))
        if i18n.get_language() == "en":
            i18n.apply_widget(self.heading)
        for report in self.private.values():
            report.auto.setChecked(False)
        if self.is_account_page():
            self.auto.setChecked(False)
            if self.watch:
                self.watch.interrupt()
                self.watch_rebase = True
        self.controls.setVisible(index not in self.private)
        self.market_metrics.setVisible(index in (0, 1, 4))
        self.auto.setEnabled(index in (0, 1, 4))
        if index in self.private:
            i18n.set_text(self.summary, {3: "当前跟单关系 · 只读", 5: "全账户永续成交 · 只读",
                                         6: "全账户永续持仓 · 只读", 7: "全账户永续挂单 · 只读"}[index])
        elif index == 2:
            i18n.set_text(self.summary, "请选择带单员并核对账户")
            self.localize()
        elif self.feed.failed:
            i18n.set_text(self.summary, "查询失败 · 仍显示上次结果" if self.feed.received_at is not None
                          else "查询失败，请重试")
        else:
            i18n.set_text(self.summary, self.code.text().strip() or "浏览公开带单员，无需 API Key")
        self._show_freshness()
        self._notice()

    def _notice(self):
        index = self.pages.currentIndex()
        live = self.is_account_page() and self.mode.currentData() == "live"
        self.notice.setProperty("state", "danger" if live else "")
        hints = {
            0: "公开仓位可能隐藏或延迟。币数和名义金额仅换算标准 USDT 线性永续。",
            1: "最近 100 条平仓记录，部分字段可能未公开。",
            2: ("实盘使用真实资金。" if live else "") + "关闭窗口或停止币安跟单不会停止 OKX 官方跟单。币安风控不覆盖 OKX。",
            3: "仅统计筛选中的当前跟单。不同币种不合计，缺失值显示为 —。时间为本地时间。",
            4: "带单员公开记录，可能延迟。按本地开平仓时间排列，不代表你的实际成交。",
            5: "最近 3 天最多 100 笔，含手动交易，无法按带单员归属。成交时间为本地时间，手续费单列。",
            6: "含手动仓位。名义价值按绝对值相加，浮盈仅汇总同币种。预估强平价会变化。",
            7: "最多显示 100 笔普通挂单，含手动委托。不含独立策略单，撤单请前往 OKX。",
        }
        self.notice.setText(hints[index])
        if i18n.get_language() == "en":
            i18n.apply_widget(self.notice)
        repolish(self.notice)

    def hideEvent(self, event):
        self.freshness_timer.stop()
        for report in self.private.values():
            report.auto.setChecked(False)
        super().hideEvent(event)

    def _public_tick(self):
        if self.auto.isChecked() and self.pages.currentIndex() in (0, 1, 4):
            self.refresh()

    def _account_tick(self):
        report = self.private.get(self.pages.currentIndex())
        if report and report.auto.isChecked() and self.isVisible():
            self.refresh()

    def _account_toggle(self, on):
        self.sender().setText("停止刷新" if on else "每 15 秒刷新")
        if i18n.get_language() == "en":
            i18n.apply_widget(self.sender())
        self._last_fills = None
        if on:
            self.account_timer.start()
            self._account_tick()
        else:
            self.account_timer.stop()

    def _toggle(self, on):
        i18n.set_text(self.auto, "停止刷新" if on else "每 15 秒刷新")
        if on:
            self._seen = None
            self.timer.start()
            self.refresh()
        else:
            self.timer.stop()

    def _run(self, job, work, credentials=None):
        if self.busy or self._closed:
            return
        self.busy = job
        # The single outstanding operation belongs to the original input revision.
        self._pending = (self._revision, time.monotonic())
        self.controls.setEnabled(False)
        self.account.setEnabled(False)
        for report in self.private.values():
            report.refresh.setEnabled(False)
            report.auto.setEnabled(False)
        i18n.set_text(self.status, "正在请求 OKX…")
        def worker():
            try:
                with OkxClient(credentials) as client:
                    data = work(client)
            except OkxError as exc:
                data, error = None, str(exc)
            except Exception as exc:
                data, error = None, f"请求失败 · {type(exc).__name__}，请核对输入和返回数据"
            else:
                error = ""
            try:
                self.completed.emit(job, data, error)
            except RuntimeError:
                # Public requests can finish after the main window has closed.
                return
        threading.Thread(target=worker, daemon=True).start()

    def load_ranks(self):
        self._run("ranks", ranked)

    def refresh(self):
        if self.busy:
            return
        report = self.private.get(self.pages.currentIndex())
        if report:
            try:
                creds = self._credentials()
            except ValueError as exc:
                report.auto.setChecked(False)
                i18n.set_text(self.status, str(exc))
                return
            self._run(report.kind, self.readers[report.kind], creds)
            return
        try:
            code = lead_code(self.code.text())
        except ValueError as exc:
            self.auto.setChecked(False)
            i18n.set_text(self.status, str(exc))
            return
        monitor = self.monitor
        self._run("snapshot", lambda c: monitor.snapshot(c, code))

    def _credentials(self):
        return Credentials(*(field.text() for field in self.tokens), mode=self.mode.currentData())

    def check(self):
        self._invalidate()
        try:
            code = lead_code(self.code.text())
            creds = self._credentials()
        except ValueError as exc:
            i18n.set_text(self.status, str(exc))
            return
        def inspect(client):
            settings = account_status(client, code)
            try:
                limits = one(client.request("public-config"))
            except OkxError:
                if not settings:
                    raise
                limits = {}  # Preserve the stop action when the public limits cannot be read.
            return settings, limits
        self._run("check", inspect, creds)

    def submit(self, start, *, amend=False):
        verified = self.verified
        if self.busy or not verified or time.monotonic() - verified[0] >= self.VERIFY_SECONDS:
            self._invalidate()
            i18n.set_text(self.status, "请先重新核对跟单状态")
            return
        _, settings, limits = verified
        if amend:
            if not start or not settings or self._loaded != settings:
                return
        elif bool(settings) == start:
            return
        t = i18n.translate
        try:
            code = lead_code(self.code.text())
            creds = self._credentials()
            plan = None
            details = t("停止跟单。已有仓位将保留，必须手动管理和平仓。")
            if start:
                plan = self.form.read(code)
                if amend:
                    amendment(plan, settings, limits)
                    previous = Plan.from_settings(code, settings)
                    details = t("修改前") + "\n" + describe(previous) + "\n\n" + t("修改后") + "\n"
                else:
                    plan.payload(limits)
                    details = t("检查并启动跟单") + "\n"
                details += describe(plan) + "\n" + self.form.hint.text()
                details += "\n" + t("由交易所执行，退出软件后仍会继续跟单。")
        except (ValueError, KeyError, TypeError) as exc:
            i18n.set_text(self.status, str(exc))
            return
        answer, ok = QInputDialog.getText(
            self, t("确认 OKX 操作"),
            f"{self.mode.currentText()} · Key …{creds.key[-4:] if len(creds.key) > 8 else '***'}\n"
            f"{t('带单员')} {code}\n{details}\n" + t("输入完整带单员代码确认操作"))
        if not ok or answer != code:
            i18n.set_text(self.status, "操作已取消，未发送请求")
            return
        if self.verified is not verified or time.monotonic() - verified[0] >= self.VERIFY_SECONDS:
            self._invalidate()
            i18n.set_text(self.status, "核对结果已过期，请重新核对")
            return
        if start and self.form.read(code) != plan:
            self._invalidate()
            i18n.set_text(self.status, "参数已更改，请重新核对。")
            return
        self._amending = amend
        self._invalidate()
        deadline = verified[0] + self.VERIFY_SECONDS
        token = self._write_cancel = threading.Event()
        self._run("write", lambda c: change_copy(c, code, plan, baseline=settings if amend else None,
                                                  deadline=deadline,
                                                  cancelled=token), creds)

    def _finish(self, job, data, error):
        if self._closed:
            return
        revision, started = self._pending or (self._revision, time.monotonic())
        self._pending = None
        self.busy = ""
        self.controls.setEnabled(True)
        self.account.setEnabled(True)
        for report in self.private.values():
            report.refresh.setEnabled(True)
            report.auto.setEnabled(True)
        if job == "write":
            self._clear_reports()
            self._write_cancel = None
            if revision != self._revision:
                i18n.set_text(self.status, "输入已变化，请在原账户核实操作结果，切勿直接重试")
                return
        if (job in ("snapshot", "check") or job in self.reports) and revision != self._revision:
            i18n.set_text(self.status, "输入已变化，已忽略上次查询结果")
            return
        if job == "check" and not error and time.monotonic() - started >= self.VERIFY_SECONDS:
            self._invalidate()
            i18n.set_text(self.status, "核对结果已过期，请重新核对")
            return
        origin = {"snapshot": "公开查询", "ranks": "带单榜", "holdings": "账户持仓",
                  "pending": "未成交挂单", "fills": "账户成交", "pnl": "跟单盈亏"}.get(job)
        if error:
            if job in self.reports:
                report = self.reports[job]
                report.auto.setChecked(False)
                report.reset(failed=True)
            if job == "snapshot":
                self.feed.failed = True
                self.profile_button.setEnabled(False)
                self.public_snapshot = None
                self.history_rows = ()
                if self.watch:
                    self.watch.interrupt()
                if self.watch_dialog:
                    self.watch_dialog.render()
                if self.pages.currentIndex() in (0, 1, 4):
                    i18n.set_text(self.summary, "查询失败 · 仍显示上次结果" if self.feed.received_at is not None
                                  else "查询失败，请重试")
                self._seen = None
            if job == "write":
                i18n.set_text(self.state, "请先回交易所核实，切勿直接重试")
            i18n.set_text(self.status, f"{origin} · {error}" if origin else error)
            self._show_freshness()
            return
        updated = "更新于 " + datetime.now().strftime("%H:%M:%S")
        i18n.set_text(self.status, f"{origin} · {updated}" if origin else updated)
        if job in self.reports:
            report = self.reports[job]
            report.show_rows(data)
            self._show_freshness()
            i18n.set_text(self.status, f"{origin} · 只读查询完成，未更改跟单设置。")
            if job == "fills" and report.auto.isChecked():
                self._last_fills, fresh = _new_rows(self._last_fills, data)
                if fresh and self.app:
                    self.app._play_sound()
                    self.app._notify("OKX", self.mode.currentData(), "orders", [
                        ({"买入": "BUY", "卖出": "SELL"}.get(r.side, "FILL"), r.instrument, "")
                        for r in fresh])
        elif job == "ranks":
            self.ranks.setProperty("nativeItems", True)
            self.ranks.clear()
            self.ranks.setProperty("_i18n_src_items", None)
            self.ranks.addItem("选择带单员")
            for code, name, count, limit in data:
                self.ranks.addItem(f"{name} · {count}/{limit} · {code}", code)
            i18n.apply_widget(self.ranks)
            if self.isVisible():
                self.ranks.showPopup()
        elif job == "snapshot":
            code, current, history, stats = data
            observed = datetime.now()
            if self.public_snapshot:
                owner, last, prior = self.public_snapshot
                if owner != code:
                    self.increases = ()
                elif 0 < (observed - last).total_seconds() <= 60:
                    changes = observed_increases(prior, current, int(observed.timestamp() * 1000))
                    self.increases = (self.increases + tuple(changes))[-200:]
            self.public_snapshot = code, observed, tuple(current)
            self.history_rows = tuple(history)
            self.profile_button.setEnabled(bool(self.history_rows or self.increases))
            if (self.watch and self.watch.code == code and not self.watch_paused
                    and not self.is_account_page()):
                resume = self.watch_rebase or not self.watch_timer.isActive()
                self.watch.update(code, current, history, resume=resume)
                self.watch_rebase = False
                if resume:
                    self.watch_timer.start()
                    i18n.set_text(self.watch_button, "查看模拟跟单")
                    i18n.set_text(self.status, "模拟跟单已恢复，暂停期间的新仓已跳过。")
            if self.watch_dialog:
                self.watch_dialog.render()
            display(self.current, current)
            display(self.history, history)
            if i18n.get_language() == "en":
                i18n.apply_widget(self.current)
                i18n.apply_widget(self.history)
            partial = sum(not p.instrument or p.contracts is None or p.opened is None for p in current)
            rate = number(stats.get("winRatio"))
            win = "—" if rate is None else f"{rate:.1%}"
            if self.pages.currentIndex() in (0, 1, 4):
                i18n.set_text(self.summary, code + ("   ·   部分字段未公开" if partial else ""))
            for field, text in zip(self.metrics, (win, str(len(current)), str(partial), str(len(history)))):
                field.setText(text)
            self.current.setEmptyHint("本次查询没有返回当前仓位")
            self.history.setEmptyHint("本次查询没有返回已平仓记录")
            events = activity(current, history)
            self.feed.show_rows(events)
            self._show_freshness()
            self._seen, fresh = _new_rows(self._seen, events)
            if fresh and self.timer.isActive() and self.app is not None:
                self.app._play_sound()
                self.app._notify("OKX", "watch", "lead", [
                    ("OPEN" if e.key[0] == "open" else "CLOSE", e.instrument,
                     {"多": "LONG", "空": "SHORT"}.get(e.side, ""))
                    for e in fresh])
        elif job == "check":
            settings, limits = data
            if self._loaded is not None and self._loaded != settings:
                self._loaded = None
                self.form.clear()
            self.verified = started, settings, limits
            self.localize()
            if settings:
                self.stop.setEnabled(True)
                self.start.hide()
                self.load_current.show()
                self.load_current.setEnabled(bool(limits))
                self.amend.show()
                self.amend.setEnabled(bool(limits) and self._loaded == settings)
            else:
                self.start.setEnabled(True)
        elif job == "write":
            if self.app:
                action = ("AMEND" if self._amending else "START") if data else "STOP"
                self.app._notify("OKX", self.mode.currentData(), "status", [(action, "", "")])
            message = "已修改跟单设置" if self._amending else "已启动交易所跟单"
            i18n.set_text(self.status, (message if data else "已停止跟单，请手动管理已有仓位")
                          + " · 请再次核对状态")

    def shutdown(self):
        self._closed = True
        self.freshness_timer.stop()
        self.clear_watch()
        self.auto.setChecked(False)
        self._clear_credentials()
