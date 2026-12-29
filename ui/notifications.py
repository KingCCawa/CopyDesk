"""Notification preferences and GUI-thread routing. No network calls in widgets."""
import itertools
import os

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QDialog, QFormLayout, QHBoxLayout, QLineEdit,
                               QPushButton, QStackedWidget, QTableWidgetItem, QVBoxLayout, QWidget)

import i18n
from core import desktop
from core.notification_store import read_settings, save_settings
from core.notifications import ACTIONS, Notifications
from network.notifications import CHANNELS, TOPICS, Settings, validate
from theme_qss import CURRENT
from ui.segments import Segments
from ui.table import DataTable
from ui.widgets import CheckBox, ComboBox, card, label


_REQUESTS = itertools.count(1)
_RESULTS = {
    "accepted": ("服务已受理，请核对实际收件。", "Accepted by service. Check delivery."),
    "auth": ("登录失败，请检查邮箱和授权码。", "Check your email and app password."),
    "rejected": ("服务拒绝，请检查绑定、权限或配额。", "Rejected. Check binding, permissions or quota."),
    "failed": ("发送失败，请检查网络和配置。", "Failed. Check connection and settings."),
    "busy": ("队列已满，消息未发送。", "Queue full. Message skipped."),
    "expired": ("消息已过期，已跳过。", "Message expired and was skipped."),
    "pending": ("正在发送测试消息…", "Sending test…"),
}


class DeliveryHistory(QDialog):
    """The parent keeps receiving events while this sheet is open."""
    def __init__(self, parent):
        super().__init__(parent)
        self.prefs = parent
        t = parent.t
        self.setWindowTitle(t("发送记录", "Delivery history"))
        self.resize(680, 424)
        self.kinds = dict(zip(TOPICS, (t("带单员操作", "Lead activity"), t("账户操作", "Account activity"),
                                      t("风控提醒", "Risk alerts"), t("跟单状态", "Copy status"))))
        self.kinds["test"] = t("测试消息", "Test message")
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        row = QHBoxLayout()
        self.channel = ComboBox()
        self.channel.addItem(t("所有渠道", "All channels"), "")
        for key, name in parent.names.items():
            self.channel.addItem(name, key)
        self.errors = CheckBox(t("仅看异常", "Issues only"))
        row.addWidget(self.channel)
        row.addWidget(self.errors)
        row.addStretch()
        self.summary = label("", "caption")
        row.addWidget(self.summary)
        root.addLayout(row)
        columns = [t("本机时间", "Local time"), t("渠道", "Channel"), t("平台", "Platform"),
                   t("类型", "Event"), t("发送结果", "Result")]
        grid = self.grid = DataTable(columns, [124, 80, 76, 115, 240], True)
        grid.setHorizontalHeaderLabels(columns)
        grid.verticalHeader().hide()
        grid.verticalHeader().setDefaultSectionSize(36)
        grid.horizontalHeader().setFixedHeight(35)
        grid.setSelectionBehavior(DataTable.SelectRows)
        grid.setEditTriggers(DataTable.NoEditTriggers)
        grid.setShowGrid(False)
        grid.setWordWrap(False)
        root.addWidget(grid)
        root.addWidget(parent.note(t("仅保留本次运行最近 50 条结果。服务受理后，请以实际收件为准。",
                                     "Last 50 results this session. Service acceptance does not confirm delivery.")))
        self.channel.currentIndexChanged.connect(self.refresh)
        self.errors.toggled.connect(self.refresh)

    def refresh(self):
        t = self.prefs.t
        selected = self.channel.currentData()
        rows = [r for r in self.prefs.service.history if not selected or r[1] == selected]
        issues = [r for r in rows if r[-1] != "accepted"]
        self.summary.setText(t(f"{len(rows)} 条 · {len(issues)} 条异常",
                               f"{len(rows)} results · {len(issues)} issues"))
        if self.errors.isChecked():
            rows = issues
        self.grid.setEmptyHint("没有符合条件的发送记录")
        self.grid.setRowCount(len(rows))
        for n, (stamp, ch, platform, topic, result) in enumerate(rows):
            values = (stamp, self.prefs.names[ch], platform or "—", self.kinds[topic],
                      t("已受理", "Accepted") if result == "accepted" else t(*_RESULTS[result]))
            for c, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                if c == 4 and result != "accepted":
                    item.setForeground(QColor(CURRENT["WARN"]))
                self.grid.setItem(n, c, item)


class NotificationDialog(QDialog):
    def __init__(self, parent, service, path, remembered, load_error=False):
        super().__init__(parent)
        self.service, self.path = service, path
        self.english = i18n.get_language() == "en"
        t = self.t
        self.setWindowTitle(t("消息通知", "Notifications"))
        self.setMinimumWidth(580)
        self.results = {}
        self.pending = {}
        self.fields = {}
        self.enabled = {}
        self.topics = {}
        cfg = service.settings
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(12)
        self.history = None
        heading = QHBoxLayout()
        heading.addWidget(label(t("按渠道设置提醒", "Choose alerts by channel"), "h2"), 1)
        recent = QPushButton(t("发送记录", "Delivery history"))
        recent.clicked.connect(self.show_history)
        heading.addWidget(recent)
        root.addLayout(heading)
        root.addWidget(self.note(t("各渠道独立选择提醒。消息含合约与操作，不含账户金额。",
                                   "Choose events separately for each channel. Alerts omit account amounts.")))
        names = ("QQ", t("微信", "WeChat"), t("钉钉", "DingTalk"), t("企业微信", "WeCom"), t("邮箱", "Email"))
        initial = CHANNELS.index(cfg.enabled[0]) if cfg.enabled else 0
        self.tabs = Segments(list(zip(names, CHANNELS)), compact=True, selected=initial,
                             name=t("通知渠道", "Channels"))
        root.addWidget(self.tabs)
        panel, body = card(16)
        root.addWidget(panel)
        body.setSpacing(10)
        self.stack = QStackedWidget()
        body.addWidget(self.stack)
        for ch, name in zip(CHANNELS, names):
            page = QWidget()
            layout = QVBoxLayout(page)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(10)
            controls = QHBoxLayout()
            box = self.enabled[ch] = CheckBox(t(f"启用{name}通知", f"Enable {name} alerts"))
            box.setChecked(ch in cfg.enabled)
            controls.addWidget(box)
            controls.addStretch()
            for title, keys in ((t("仅风控", "Risk only"), ("risk",)), (t("全选", "All"), TOPICS)):
                preset = QPushButton(title)
                preset.setProperty("role", "secondary")
                preset.clicked.connect(lambda _, channel=ch, selected=keys:
                                       self.set_topics(channel, selected))
                controls.addWidget(preset)
            layout.addLayout(controls)
            types = QHBoxLayout()
            self.topics[ch] = {}
            selected = cfg.topics_for(ch)
            for key, title in zip(TOPICS, (t("带单员操作", "Lead activity"), t("账户操作", "Account activity"),
                                           t("风控提醒", "Risk alerts"), t("跟单状态", "Copy status"))):
                event = self.topics[ch][key] = CheckBox(title)
                event.setChecked(key in selected)
                event.toggled.connect(self.summary)
                types.addWidget(event)
            layout.addLayout(types)
            form = QFormLayout()
            form.setVerticalSpacing(7)
            if ch in ("qq", "wechat"):
                hint = t(f"在 PushPlus 绑定个人{name}，填入个人令牌。消息会经过 PushPlus 转发。",
                         f"Link your {name} account to PushPlus and enter your personal token. PushPlus relays the message.")
                form.addRow("PushPlus Token", self.field(ch, private=True))
            elif ch in ("ding", "wecom"):
                hint = t("粘贴群机器人的完整 Webhook。群成员均可见消息。", "Enter the full robot webhook. All group members can read alerts.")
                form.addRow("Webhook", self.field(ch, "https://…", True))
                if ch == "ding":
                    hint += t(" 如用关键词，请设为 CopyDesk。", " For keyword filtering, use CopyDesk.")
                    form.addRow(t("加签密钥", "Signing secret"), self.field("secret", t("选填", "Optional"), True))
            else:
                hint = t("使用邮箱服务商提供的 SMTP 服务和授权码。", "Use your provider’s SMTP server and app password.")
                row = QHBoxLayout()
                row.addWidget(self.field("host", "smtp.example.com"), 1)
                self.security = ComboBox()
                self.security.addItems(["SSL", "STARTTLS"])
                self.security.setCurrentText(cfg.security)
                row.addWidget(self.security)
                port = self.field("port")
                port.setFixedWidth(78)
                port.setAccessibleName(t("端口", "Port"))
                self.security.currentIndexChanged.connect(lambda i: port.setText(("465", "587")[i]))
                row.addWidget(port)
                form.addRow("SMTP", row)
                form.addRow(t("发件邮箱", "From"), self.field("user", "you@example.com"))
                form.addRow(t("授权码", "App password"), self.field("password", private=True))
                form.addRow(t("收件邮箱", "To"), self.field("recipient", t("留空发给自己", "Blank sends to yourself")))
            layout.addWidget(self.note(hint))
            layout.addLayout(form)
            layout.addStretch()
            self.stack.addWidget(page)
        line = QHBoxLayout()
        self.test_btn = QPushButton(t("发送测试消息", "Send test now"))
        self.test_btn.clicked.connect(self.send_test)
        line.addWidget(self.test_btn)
        self.result = self.note("")
        line.addWidget(self.result, 1)
        body.addLayout(line)
        self.tabs.currentIndexChanged.connect(self.select)
        self.active = self.note("")
        root.addWidget(self.active)
        self.names = dict(zip(CHANNELS, names))
        for box in self.enabled.values():
            box.toggled.connect(self.summary)
        self.summary()
        self.fields["host"].textEdited.connect(self.fields["password"].clear)
        self.security.currentIndexChanged.connect(self.edited)
        self.select(initial)
        caption = t("保存到本机（Windows 当前用户加密）", "Remember on this PC (Windows user encryption)") if os.name == "nt" else t(
            "保存到本机（仅当前用户可读，明文）", "Remember locally (owner-only, plain text)")
        self.remember = CheckBox(caption)
        self.remember.setChecked(remembered)
        root.addWidget(self.remember)
        root.addWidget(self.note(t("取消勾选并保存会清除本机通知配置，仅本次运行生效。测试会立即发往当前渠道。",
                                   "Uncheck and save to remove stored settings and use this session only. Tests send immediately, even for disabled channels.")))
        self.warning = self.note("")
        self.warning.setVisible(load_error)
        if load_error:
            self.warning.setText(t("本机配置读取失败，通知已关闭。保存会替换原配置。", "Could not load settings. Alerts are off. Saving replaces stored settings."))
        root.addWidget(self.warning)
        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = QPushButton(t("取消", "Cancel"))
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self.save_btn = QPushButton(t("保存并应用", "Save and apply"))
        self.save_btn.setProperty("role", "accent")
        self.save_btn.clicked.connect(self.apply)
        buttons.addWidget(self.save_btn)
        root.addLayout(buttons)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)

    def t(self, zh, en):
        return en if self.english else zh

    def note(self, text):
        item = label(text, "help")
        item.setWordWrap(True)
        return item

    def field(self, key, placeholder="", private=False):
        edit = self.fields[key] = QLineEdit()
        if private:
            edit.setEchoMode(QLineEdit.Password)
        edit.setPlaceholderText(placeholder)
        edit.setText(getattr(self.service.settings, key))
        edit.textEdited.connect(self.edited)
        return edit

    def set_topics(self, ch, keys):
        for key, box in self.topics[ch].items():
            box.setChecked(key in keys)

    def summary(self):
        groups = []
        for ch, box in self.enabled.items():
            if box.isChecked():
                count = sum(item.isChecked() for item in self.topics[ch].values())
                groups.append(f"{self.names[ch]} {count}/{len(TOPICS)}")
        self.active.setText(self.t("保存后 · ", "After saving · ") +
                            ("   ".join(groups) if groups else self.t("全部关闭", "All off")))

    def edited(self):
        self.results[self.tabs.currentData()] = ""
        self.select(self.tabs.currentIndex())

    def draft(self):
        return Settings(enabled=tuple(k for k, v in self.enabled.items() if v.isChecked()),
                        topics=self.service.settings.topics,
                        routes=tuple((ch, tuple(key for key, box in choices.items() if box.isChecked()))
                                     for ch, choices in self.topics.items()),
                        security=self.security.currentText(),
                        **{k: v.text() if k == "password" else v.text().strip() for k, v in self.fields.items()})

    def select(self, index):
        self.stack.setCurrentIndex(index)
        ch = CHANNELS[index]
        self.test_btn.setEnabled(ch not in self.pending)
        status = self.results.get(ch, self.service.last.get(ch))
        self.result.setText(self.t(*_RESULTS[status]) if status else "")

    def show_history(self):
        if self.history is None:
            self.history = DeliveryHistory(self)
        self.history.refresh()
        self.history.open()

    def receive(self, receipt):
        if self.history is not None and self.history.isVisible():
            self.history.refresh()
        ch = receipt.channel
        if receipt.test_id:
            if self.pending.get(ch) != receipt.test_id:
                return
            del self.pending[ch]
            if self.results.get(ch) == "pending":
                self.results[ch] = receipt.result
        self.select(self.tabs.currentIndex())

    def check(self, cfg, ch):
        try:
            validate(cfg, ch)
            return True
        except ValueError:
            self.tabs.setCurrentIndex(CHANNELS.index(ch))
            self.result.setText(self.t("请检查必填项和格式。", "Check required fields and formatting."))
            return False

    def send_test(self):
        ch = self.tabs.currentData()
        cfg = self.draft()
        if ch not in self.pending and self.check(cfg, ch):
            self.pending[ch] = next(_REQUESTS)
            self.results[ch] = "pending"
            self.select(self.tabs.currentIndex())
            self.service.test(ch, cfg, self.pending[ch], self.english)

    def apply(self):
        cfg = self.draft()
        for ch in cfg.enabled:
            if not cfg.topics_for(ch):
                self.tabs.setCurrentIndex(CHANNELS.index(ch))
                self.result.setText(self.t("请至少选择一种提醒，或关闭此渠道。",
                                           "Select an event or disable this channel."))
                return
            if not self.check(cfg, ch):
                return
        try:
            save_settings(self.path, cfg, self.remember.isChecked())
        except (OSError, ValueError):
            self.warning.setText(self.t("保存失败，仍使用原配置。", "Save failed. Previous settings are still active."))
            self.warning.show()
            return
        if cfg != self.service.settings:
            self.service.configure(cfg)
        self.accept()


class NotificationsMixin:
    def _init_notifications(self):
        self._notice_path = desktop.DATA / "notifications.dat"
        self._notification_dialog = None
        self._notice_error = False
        self._remember_notifications = os.name == "nt"
        cfg = Settings()
        if self._net_allowed:
            try:
                cfg = read_settings(self._notice_path)
                self._remember_notifications |= self._notice_path.is_file()
            except (OSError, ValueError, TypeError, RecursionError):
                self._notice_error = True
        self.notifications = Notifications(self.events.put, cfg)

    def _open_notifications(self):
        if not self._net_allowed or self._offline:
            return
        dialog = NotificationDialog(self, self.notifications, self._notice_path,
                                    self._remember_notifications, self._notice_error)
        self._notification_dialog = dialog
        try:
            if dialog.exec():
                self._remember_notifications = dialog.remember.isChecked()
                self._notice_error = False
        finally:
            self._notification_dialog = None
            dialog.deleteLater()

    def _receive_notification(self, receipt):
        if not self.notifications.remember(receipt):
            return
        if not receipt.test_id:
            previous = self.notifications.last.get(receipt.channel)
            self.notifications.last[receipt.channel] = receipt.result
            if receipt.result != "accepted" and previous != receipt.result:
                text = ("通知发送异常，请检查消息通知设置。", "Delivery issue. Check notification settings.")
                if not self.statusBar().currentMessage():
                    self.statusBar().showMessage(text[i18n.get_language() == "en"], 8000)
        if self._notification_dialog:
            self._notification_dialog.receive(receipt)

    def _notify(self, platform, mode, topic, entries):
        if self._net_allowed and not self._offline and not self.notifications.closed:
            self.notifications.notify(platform, mode, topic, entries, i18n.get_language() == "en")

    def _queue_notice_action(self, action):
        # Runs on the execution thread. Forward only action labels, never the full record.
        generation = self.notifications.generation
        kind = action.get("type")
        if not self.notifications.settings.enabled or kind not in ACTIONS:
            return
        broker = self._broker_sig
        if not broker or broker[0] not in ("live", "testnet"):
            return
        if kind == "CLOSE_FOLLOW" and action.get("cancel_only"):
            kind = "ENTRY_CANCELLED"
        topic = "risk" if kind == "LIQ_GUARD" else "orders"
        entry = (kind, action.get("symbol"), action.get("side"))
        self.events.put(("notice_action", generation, broker[0], topic, entry))
