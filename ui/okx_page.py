"""Embedded OKX workspace, with one outstanding network operation at a time."""
import threading
import time
from datetime import datetime

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QGridLayout, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QPushButton, QTabWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

import i18n
from ui.navigation import Navigation
from ui.table import DataTable
from ui.widgets import ComboBox, card, label, repolish, scroll_host

from network.okx import OkxClient, Credentials, OkxError
from core.okx import (LeadMonitor, Plan, account_status, change_copy, lead_code,
                      number, one, ranked)


def fmt(value):
    if value is None:
        return "—"
    if value and abs(value) < 0.00000001:
        return f"{value:.3E}"
    return f"{value:,.8f}".rstrip("0").rstrip(".")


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
    grid = DataTable(titles, [144, 53, 82, 82, 108, 108, 114, 110, 144], False)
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
        self.busy = ""
        self._revision = 0
        self._pending = None
        self._closed = False
        self._write_cancel = None
        self.verified = None
        self.completed.connect(self._finish, Qt.QueuedConnection)
        self.timer = QTimer(self)
        self.timer.setInterval(15000)
        self.timer.timeout.connect(self.refresh)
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
        layout = QHBoxLayout()
        for heading in ("30 天胜率", "当前仓位", "信息不完整", "已平仓样本"):
            box, col = card(13)
            col.addWidget(label(heading, "caption"))
            col.addSpacing(4)
            metric = label("—", "h1")
            col.addWidget(metric)
            layout.addWidget(box, 1)
            self.metrics.append(metric)
        root.addLayout(layout)
        self.current = table(False)
        self.history = table(True)
        self.pages.addTab(self.current, "当前带单")
        self.pages.addTab(self.history, "历史平仓")
        account_area, self.account = scroll_host()
        self.pages.addTab(account_area, "OKX 官方跟单")
        self.navigation = Navigation(self.pages, symbols=("equity", "trades", "settings"))
        body.addWidget(self.navigation)
        body.addWidget(work, 1)
        self.pages.currentChanged.connect(self._tab_changed)
        self._account_form()
        root.addWidget(self.pages, 1)
        self.notice = plain("公开仓位可能隐藏或延迟。币数和名义金额仅换算标准 USDT 线性永续。")
        self.notice.setProperty("role", "caption")
        root.addWidget(self.notice)
        self.status = plain("退出程序会停止刷新，已开启的 OKX 官方跟单将继续。")
        root.addWidget(self.status)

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
            field.textChanged.connect(self._invalidate)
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
        setup.addWidget(label("逐仓固定金额跟单", "h2"))
        self.instruments = QLineEdit()
        self.instruments.setPlaceholderText("例如 BTC-USDT-SWAP,ETH-USDT-SWAP")
        setup.addWidget(self.instruments)
        fields = QGridLayout()
        fields.setSpacing(10)
        self.amounts = []
        for i, name in enumerate(("每单金额", "总额度", "总止损")):
            field = QLineEdit()
            field.setPlaceholderText("USDT")
            field.setAccessibleName(name)
            self.amounts.append(field)
            fields.addWidget(label(name, "caption"), i, 0)
            fields.addWidget(field, i, 1)
        setup.addLayout(fields)
        self.start = button("检查并启动跟单", lambda: self.submit(True))
        self.start.setProperty("role", "accent")
        self.stop = button("停止跟单并保留仓位", lambda: self.submit(False))
        setup.addWidget(self.start)
        setup.addWidget(self.stop)
        setup.addStretch()
        note = plain("总额度不代表最大亏损。停止后须自行管理已有仓位。")
        note.setProperty("role", "help")
        setup.addWidget(note)
        self._invalidate()

    def _invalidate(self, *_):
        self._revision += 1
        if self._write_cancel is not None:
            self._write_cancel.set()
        self.verified = None
        self.start.setEnabled(False)
        self.stop.setEnabled(False)
        self.state.setText("请先核对当前带单员的跟单状态")

    def _clear_credentials(self):
        for field in self.tokens:
            field.clear()
        self._invalidate()
        self.status.setText("凭证已清空，交易所跟单关系未变更")

    def _environment(self, *_):
        self._notice()
        self.summary.setText("切换环境后请重新验证")
        for field in self.tokens + self.amounts + [self.instruments]:
            field.clear()
        self._invalidate()

    def _new_code(self, *_):
        self.auto.setChecked(False)
        self._invalidate()
        self.ranks.setCurrentIndex(0)
        for t in (self.current, self.history):
            t.setEmptyHint("点击「查询仓位」获取当前带单员的数据")
        for field in self.amounts + [self.instruments]:
            field.clear()
        for t in (self.current, self.history):
            t.setRowCount(0)
        self._seen = None
        for field in self.metrics:
            field.setText("—")
        self.summary.setText("等待查询")
        self.status.setText("尚未更改交易所跟单关系")

    def _select(self, index):
        code = self.ranks.itemData(index)
        if code:
            self.code.setText(code)
            self.ranks.setCurrentIndex(index)
            self.refresh()

    def _tab_changed(self, index):
        titles = self.pages.property("_i18n_src_tab")
        self.heading.setText(titles[index] if titles else self.pages.tabText(index))
        if i18n.get_language() == "en":
            i18n.apply_widget(self.heading)
        if index == 2:
            self.auto.setChecked(False)
        self.auto.setEnabled(index != 2)
        self._notice()

    def _notice(self):
        private = self.pages.currentIndex() == 2
        live = private and self.mode.currentData() == "live"
        self.notice.setProperty("state", "danger" if live else "")
        self.notice.setText(("实盘使用真实资金。" if live else "") +
                            ("关闭窗口或停止币安跟单不会停止 OKX 官方跟单。币安风控不覆盖 OKX。"
                             if private else "最近 100 条平仓记录，部分字段可能未公开。" if self.pages.currentIndex() == 1
                             else "公开仓位可能隐藏或延迟。币数和名义金额仅换算标准 USDT 线性永续。"))
        repolish(self.notice)

    def _toggle(self, on):
        self.auto.setText("停止刷新" if on else "每 15 秒刷新")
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
        self.status.setText("正在请求 OKX…")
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
        try:
            code = lead_code(self.code.text())
        except ValueError as exc:
            self.auto.setChecked(False)
            self.status.setText(str(exc))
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
            self.status.setText(str(exc))
            return
        def inspect(client):
            settings = account_status(client, code)
            limits = {} if settings else one(client.request("public-config"))
            return settings, limits
        self._run("check", inspect, creds)

    def submit(self, start):
        verified = self.verified
        if self.busy or not verified or time.monotonic() - verified[0] >= self.VERIFY_SECONDS:
            self._invalidate()
            self.status.setText("请先重新核对跟单状态")
            return
        _, settings, limits = verified
        if bool(settings) == start:
            return
        try:
            code = lead_code(self.code.text())
            creds = self._credentials()
            plan = None
            details = "停止跟单。已有仓位将保留，必须手动管理和平仓。"
            if start:
                plan = Plan(code, self.instruments.text(), *(f.text().strip() for f in self.amounts))
                payload = plan.payload(limits)
                details = (f"启动逐仓固定金额跟单 · {payload['instId']}\n每单 {plan.amount} USDT"
                           f" · 总额度 {plan.total} USDT · 总止损 {plan.stop} USDT\n"
                           "由交易所执行，退出软件后仍会继续跟单。")
        except (ValueError, KeyError) as exc:
            self.status.setText(str(exc))
            return
        answer, ok = QInputDialog.getText(
            self, "确认 OKX 操作",
            f"{self.mode.currentText()} · Key 尾号 {creds.key[-4:] if len(creds.key) > 8 else '***'}\n带单员 {code}\n{details}\n"
            "输入完整带单员代码确认操作")
        if not ok or answer != code:
            self.status.setText("操作已取消，未发送请求")
            return
        if self.verified is not verified or time.monotonic() - verified[0] >= self.VERIFY_SECONDS:
            self._invalidate()
            self.status.setText("核对结果已过期，请重新核对")
            return
        self._invalidate()
        deadline = verified[0] + self.VERIFY_SECONDS
        token = self._write_cancel = threading.Event()
        self._run("write", lambda c: change_copy(c, code, plan, deadline=deadline,
                                                  cancelled=token), creds)

    def _finish(self, job, data, error):
        if self._closed:
            return
        revision, started = self._pending or (self._revision, time.monotonic())
        self._pending = None
        self.busy = ""
        self.controls.setEnabled(True)
        self.account.setEnabled(True)
        if job == "write":
            self._write_cancel = None
            if revision != self._revision:
                self.status.setText("输入已变化，请在原账户核实操作结果，切勿直接重试")
                return
        if job in ("snapshot", "check") and revision != self._revision:
            self.status.setText("输入已变化，已忽略上次查询结果")
            return
        if job == "check" and not error and time.monotonic() - started >= self.VERIFY_SECONDS:
            self._invalidate()
            self.status.setText("核对结果已过期，请重新核对")
            return
        if error:
            if job == "snapshot":
                self.summary.setText("查询失败 · 仍显示上次结果")
                self._seen = None
            if job == "write":
                self.state.setText("请先回交易所核实，切勿直接重试")
            self.status.setText(error)
            return
        self.status.setText("更新于 " + datetime.now().strftime("%H:%M:%S"))
        if job == "ranks":
            self.ranks.clear()
            self.ranks.setProperty("_i18n_src_items", None)
            self.ranks.addItem("选择带单员")
            for code, name, count, limit in data:
                self.ranks.addItem(f"{name} · {count}/{limit} · {code}", code)
            if self.isVisible():
                self.ranks.showPopup()
        elif job == "snapshot":
            code, current, history, stats = data
            display(self.current, current)
            display(self.history, history)
            partial = sum(not p.instrument or p.contracts is None or p.opened is None for p in current)
            rate = number(stats.get("winRatio"))
            win = "—" if rate is None else f"{rate:.1%}"
            self.summary.setText(code + ("   ·   部分字段未公开" if partial else ""))
            for field, text in zip(self.metrics, (win, str(len(current)), str(partial), str(len(history)))):
                field.setText(text)
            self.current.setEmptyHint("本次查询没有返回当前仓位")
            self.history.setEmptyHint("本次查询没有返回已平仓记录")
            keys = {(kind, row.ref) for kind, rows in (("open", current), ("closed", history)) for row in rows}
            if (self._seen is not None and keys - self._seen and self.timer.isActive()
                    and self.app is not None):
                self.app._play_sound()
            self._seen = keys
        elif job == "check":
            settings, limits = data
            self.verified = started, settings, limits
            self.summary.setText(lead_code(self.code.text()) + "   ·   " + self.mode.currentText())
            if settings:
                self.state.setText(f"跟单中 · 总额度 {settings.get('copyTotalAmt', '—')} USDT"
                                   f" · 总止损 {settings.get('slTotalAmt') or '—'} USDT")
                self.stop.setEnabled(True)
            else:
                self.state.setText(f"未跟单 · 最低每单 {limits.get('minCopyAmt', '—')} USDT")
                self.start.setEnabled(True)
        elif job == "write":
            self.status.setText(("已启动交易所跟单" if data else "已停止跟单，请手动管理已有仓位")
                                + " · 请再次核对状态")

    def shutdown(self):
        self._closed = True
        self.auto.setChecked(False)
        self._clear_credentials()
