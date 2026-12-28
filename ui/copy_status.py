"""Display only local diagnostics. The page has no broker or engine controls."""
from dataclasses import dataclass
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QGridLayout, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

import i18n
from core.workspace import Observation, OrderSummary, Sync
from ui.widgets import card, hline, label, repolish, scroll_host


@dataclass(frozen=True)
class Status:
    mode: str
    running: bool
    following: bool
    observation: Observation
    orders: OrderSummary | None


def describe(status, english):
    """The visible values are also the complete, allowlisted clipboard payload."""
    def t(zh, en):
        return en if english else zh

    obs, orders = status.observation, status.orders
    mode = t("实盘", "Live") if status.mode == "live" else t("测试网", "Testnet")
    if status.following:
        activity = t("跟单中", "Copying") if status.running else t("跟单已开 · 待轮询", "Copy enabled · Waiting")
    else:
        activity = t("仅监控", "Monitoring only") if status.running else t("已暂停", "Paused")
    sync, hint = {
        Sync.UNBOUND: (t("账户未确认", "Not verified"),
                       t("核对账户与执行环境，再同步账户。", "Check the account and execution mode, then sync.")),
        Sync.WAITING: (t("等待新快照", "Waiting"),
                       t("等待当前账户、参数和带单员完成同步。", "Waiting for a snapshot for this account, configuration and trader.")),
        Sync.FAILED: (t("同步失败", "Sync failed"),
                      t("请在事件日志中查看最近一次失败原因。", "Open the event log to review the latest sync failure.")),
        Sync.STALE: (t("数据过期", "Stale"),
                     t("数据已过期，暂不展示订单数量。", "Order counts are hidden until the next fresh snapshot.")),
        Sync.CURRENT: (t("已同步", "Synced"),
                       t("仅展示本地记录。启动跟单仍需核对并确认。", "Local records only. Starting copy trading requires confirmation.")),
    }[obs.sync]
    if orders and orders.needs_review:
        hint = t("有待处理事项，请打开风控中心逐项核对。", "Review outstanding items in the Risk Center.")
    elif orders and status.following:
        hint = t("停止跟单后，已有仓位和挂单仍可能保留。", "Stopping copy trading can leave positions and orders open.")
    age = "—" if obs.age is None else f"{int(obs.age)} s"
    rows = (
        (t("快照距今", "Snapshot age"), age, obs.sync is Sync.STALE),
        (t("入场挂单", "Pending entries"), str(orders.pending) if orders else "—", False),
        (t("委托与成交待核实", "Unverified orders / fills"),
         f"{orders.unsettled}" if orders else "—", orders and orders.unsettled),
        (t("撤单待重试", "Cancel retries"), str(orders.cancel_retries) if orders else "—", orders and orders.cancel_retries),
        (t("待处理平仓 / 余量", "Deferred exits / residuals"),
         f"{orders.deferred} / {orders.residuals}" if orders else "—", orders and (orders.deferred or orders.residuals)),
        (t("止损异常或未确认", "Stops needing review"), str(orders.stop_issues) if orders else "—", orders and orders.stop_issues),
        (t("委托核对", "Order reconciliation"),
         (t("已完成", "Complete") if orders.ready else t("未完成", "Incomplete")) if orders else "—", orders and not orders.ready),
        (t("风控锁定", "Risk lock"),
         (t("已锁定", "Locked") if orders.locked else t("未锁定", "Unlocked")) if orders else "—", orders and orders.locked),
    )
    return mode, activity, sync, hint, rows


def field(role=""):
    widget = label("", role)
    widget.setTextFormat(Qt.PlainText)
    widget.setProperty("keepNativeLanguage", True)
    return widget


def update(widget, text, alert=False):
    if widget.text() != text:
        widget.setText(text)
    state = "danger" if alert else "idle"
    if widget.property("state") != state:
        widget.setProperty("state", state)
        repolish(widget)


class CopyStatusPage(QWidget):
    def __init__(self, read_status, navigate):
        super().__init__()
        self.read_status = read_status
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        area, host = scroll_host()
        outer.addWidget(area)
        body = QVBoxLayout(host)
        body.setContentsMargins(0, 0, 4, 0)
        body.setSpacing(12)
        self.summary, self.captions = [], []
        cards = QHBoxLayout()
        for _ in range(3):
            box, column = card(14)
            caption, value = field("caption"), field("h2")
            column.addWidget(caption)
            column.addSpacing(6)
            column.addWidget(value)
            self.captions.append(caption)
            self.summary.append(value)
            cards.addWidget(box, 1)
        body.addLayout(cards)
        box, column = card(16)
        self.hint = field("section")
        self.hint.setWordWrap(True)
        column.addWidget(self.hint)
        column.addSpacing(12)
        column.addWidget(hline())
        column.addSpacing(10)
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(10)
        self.rows = []
        for i in range(8):
            key, value = field("caption"), field("section")
            value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            key.setWordWrap(True)
            self.rows.append((key, value))
            grid.addWidget(key, i, 0)
            grid.addWidget(value, i, 1)
        grid.setColumnStretch(0, 1)
        column.addLayout(grid)
        body.addWidget(box)
        controls = QHBoxLayout()
        for caption, page in (("仓位对账", "positions"), ("风控中心", "risk"), ("事件日志", "log")):
            button = QPushButton(caption)
            button.clicked.connect(lambda checked=False, dest=page: navigate(dest))
            controls.addWidget(button)
        controls.addStretch()
        self.copy = QPushButton("复制状态摘要")
        self.copy.clicked.connect(self.copy_summary)
        controls.addWidget(self.copy)
        body.addLayout(controls)
        self.note = field("caption")
        self.note.setWordWrap(True)
        body.addWidget(self.note)
        body.addStretch()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def refresh(self):
        if not self.isVisible():
            return
        status = self.read_status()
        if status is None:
            return
        english = i18n.get_language() == "en"
        headings = ("Environment", "Session", "Account sync") if english else ("执行环境", "运行状态", "账户同步")
        mode, activity, sync, hint, rows = describe(status, english)
        for item, title in zip(self.captions, headings):
            update(item, title)
        update(self.summary[0], mode, status.mode == "live")
        update(self.summary[1], activity)
        update(self.summary[2], sync, status.observation.sync in (Sync.STALE, Sync.FAILED))
        update(self.hint, hint, bool(status.orders and status.orders.needs_review))
        for (key, value), (title, text, alert) in zip(self.rows, rows):
            update(key, title)
            update(value, text, alert)
        update(self.note, "Read-only. The summary excludes account IDs, trader IDs, symbols and amounts."
               if english else "本页只读。摘要不含账户、带单员 ID、交易对和金额。")

    def copy_summary(self):
        if not self.isVisible():
            return
        status = self.read_status()
        if status is None:
            return
        english = i18n.get_language() == "en"
        mode, activity, sync, hint, rows = describe(status, english)
        lines = ["CopyDesk  ·  " + datetime.now().astimezone().isoformat(timespec="seconds"),
                 "  ·  ".join((mode, activity, sync)), hint]
        lines.extend(f"{key}  {value}" for key, value, _ in rows)
        QApplication.clipboard().setText("\n".join(lines))
        self.window().statusBar().showMessage("Summary copied" if english else "已复制状态摘要", 3500)
