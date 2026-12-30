"""Optional device authorization for expanding the local trial list."""
import math
import threading
import time

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QListWidget, QMessageBox
from PySide6.QtWidgets import QApplication, QHBoxLayout, QPlainTextEdit, QPushButton

import i18n
from core.targets import binance_id
from feed import EXAMPLE_PORTFOLIO_ID
from network import github_star
from ui.guide import REPOSITORY
from ui.sheet import Sheet
from ui.widgets import label


class VerifyStar(Sheet):
    issued = Signal(str)
    expires = Signal(float)
    checked = Signal(str)

    def __init__(self, parent):
        super().__init__(parent, 520)
        self.cancel = threading.Event()
        self.issued.connect(self.show_code, Qt.QueuedConnection)
        self.checked.connect(self.finish, Qt.QueuedConnection)
        self.countdown = QTimer(self)
        self.countdown.setInterval(1000)
        self.countdown.timeout.connect(self.tick)
        self.deadline = 0.
        self.expires.connect(self.set_deadline, Qt.QueuedConnection)
        self.finished.connect(self.stop)
        self.in_progress = False
        t = i18n.translate
        self.setWindowTitle(t("验证 GitHub Star"))
        self.body.addWidget(label(self.windowTitle(), "pageTitle"))
        self.from_studio = getattr(parent, "studio", None) is not None
        if self.from_studio:
            text = ("Verify your Star on KingCCawa/CopyDesk for Starlight Studio. "
                    "This is a read-only check. CopyDesk never stars for you or saves your token."
                    if i18n.get_language() == "en" else
                    "验证后可使用星夜工作室。仅读取当前账号对 KingCCawa/CopyDesk 的 Star 状态，不会代点或保存令牌。")
        else:
            text = t("前三位可直接模拟跟单。已有 Star 的用户可以添加更多交易员，人数不设上限。"
                     "验证仅查询当前账号对 KingCCawa/CopyDesk 的 Star 状态，不会代点或保存令牌。")
        intro = label(text, "caption")
        intro.setWordWrap(True)
        self.body.addWidget(intro)
        self.code = label("", "pageTitle")
        self.code.setAlignment(Qt.AlignCenter)
        self.code.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.code.hide()
        self.body.addWidget(self.code)
        self.remaining = label("", "caption")
        self.remaining.setAlignment(Qt.AlignCenter)
        self.remaining.hide()
        self.body.addWidget(self.remaining)
        self.note = label()
        self.note.setWordWrap(True)
        self.body.addWidget(self.note)
        repo = QPushButton(t("查看 GitHub 项目 ↗"))
        repo.setObjectName("textAction")
        repo.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(REPOSITORY)))
        links = QHBoxLayout()
        links.addWidget(repo)
        self.use_cli = QPushButton(t("改用本机 GitHub CLI"))
        self.use_cli.setObjectName("textAction")
        self.use_cli.setAutoDefault(False)
        self.use_cli.clicked.connect(self.switch_cli)
        links.addWidget(self.use_cli)
        self.body.addLayout(links)
        help_row = QHBoxLayout()
        self.install_cli = QPushButton(t("安装 GitHub CLI ↗"))
        self.install_cli.setAutoDefault(False)
        self.install_cli.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://cli.github.com/")))
        self.copy_login = QPushButton(t("复制登录命令"))
        self.copy_login.setAutoDefault(False)
        self.copy_login.clicked.connect(self.copy_login_command)
        for button in (self.install_cli, self.copy_login):
            help_row.addWidget(button)
            button.hide()
        self.body.addLayout(help_row)
        actions = QHBoxLayout()
        close = QPushButton(t("取消" if self.from_studio else "返回模拟跟单"))
        close.clicked.connect(self.reject)
        self.action = QPushButton(t("使用 GitHub 验证"))
        self.action.setProperty("role", "accent")
        self.action.clicked.connect(self.start)
        actions.addWidget(close)
        actions.addWidget(self.action, 2)
        self.body.addLayout(actions)
        repo.setAutoDefault(False)
        close.setAutoDefault(False)
        self.action.setDefault(True)
        self.action.setFocus()
        self.cli = not github_star.client_id()
        cli_available = bool(github_star.cli_path())
        self.use_cli.setVisible(cli_available and not self.cli)
        if self.cli and cli_available:
            self.switch_cli()
        elif self.cli:
            self.finish("unconfigured")
        else:
            self.note.setText(t("请仅在 github.com/login/device 输入本窗口显示的代码。"))

    def copy_login_command(self):
        QApplication.clipboard().setText("gh auth login --hostname github.com")
        self.copy_login.setText(i18n.translate("已复制登录命令"))

    def switch_cli(self):
        if self.in_progress:
            return
        self.cli = True
        self.install_cli.hide()
        self.copy_login.hide()
        self.use_cli.hide()
        self.action.setText(i18n.translate("使用本机 GitHub CLI 验证"))
        self.note.setText(i18n.translate("将用本机 gh 已登录的账号只读核对 Star。"))

    def clear_code(self):
        self.countdown.stop()
        self.remaining.hide()
        self.code.clear()
        self.code.hide()

    def stop(self):
        self.cancel.set()
        self.clear_code()

    def set_deadline(self, deadline):
        if self.cancel.is_set():
            return
        self.deadline = deadline
        self.tick()
        self.countdown.start()

    def tick(self):
        seconds = max(0, math.ceil(self.deadline - time.monotonic()))
        if seconds == 0:
            self.clear_code()
            self.action.setEnabled(False)
            self.note.setText(i18n.translate("正在等待 GitHub 返回验证结果…"))
            return
        self.remaining.setText(f"{i18n.translate('设备码有效时间')}  {seconds//60:02d}:{seconds%60:02d}")
        self.remaining.show()

    def start(self):
        if self.cancel.is_set():
            return
        if self.code.text():
            if self.deadline and time.monotonic() >= self.deadline:
                self.tick()
                return
            QApplication.clipboard().setText(self.code.text())
            if not QDesktopServices.openUrl(QUrl(github_star.DEVICE_URL)):
                self.note.setText(i18n.translate("代码已复制，请在浏览器打开 github.com/login/device。"))
            return
        if self.in_progress:
            return
        if self.cli and not self.install_cli.isHidden():
            if github_star.cli_path():
                self.switch_cli()
                self.adjustSize()
            else:
                self.finish("unconfigured")
            return
        self.in_progress = True
        self.action.setEnabled(False)
        self.use_cli.setEnabled(False)
        self.note.setText(i18n.translate("正在通过 GitHub CLI 查询 Star…" if self.cli else "正在向 GitHub 请求设备码…"))
        cli, cancel = self.cli, self.cancel

        def worker():
            try:
                status = github_star.cli_verify(cancel) if cli else github_star.verify(
                    self.issued.emit, cancel, on_deadline=self.expires.emit)
            except Exception:
                # Never forward a raw network exception or command output to the UI.
                status = "error"
            if not cancel.is_set():
                try:
                    self.checked.emit(status)
                except RuntimeError:
                    pass

        threading.Thread(target=worker, daemon=True).start()

    def show_code(self, code):
        if self.cancel.is_set():
            return
        if self.deadline and time.monotonic() >= self.deadline:
            return
        self.code.setText(code)
        self.code.show()
        self.note.setText(i18n.translate("请仅在 github.com/login/device 输入本窗口显示的代码。"))
        self.action.setText(i18n.translate("复制代码并打开 GitHub ↗"))
        self.action.setEnabled(True)
        self.adjustSize()

    def finish(self, status):
        if self.cancel.is_set():
            return
        self.in_progress = False
        self.use_cli.setEnabled(True)
        self.clear_code()
        self.deadline = 0.
        if status == "verified":
            self.accept()
            return
        self.action.setEnabled(True)
        if status in ("unconfigured", "disabled"):
            # An unavailable device flow must not loop the user back to it.
            self.cli = True
            self.use_cli.hide()
            if github_star.cli_path():
                self.switch_cli()
            else:
                self.install_cli.show()
                self.copy_login.show()
                self.action.setText(i18n.translate("重新检测 GitHub CLI"))
        else:
            self.action.setText(i18n.translate("重新验证"))
            self.install_cli.hide()
            self.copy_login.setVisible(status == "cli_error" or (self.cli and status == "invalid_token"))
        message = {
            "unconfigured": "未检测到 GitHub CLI。安装后在终端运行 gh auth login，再点重新检测。如果仍未找到，请重启 CopyDesk。前三位无需登录。",
            "network": "网络连接中断，已重试两次。请检查网络后再试。",
            "rate_limit": "GitHub 暂时限制了请求频率，请稍后重新验证。",
            "disabled": "此 GitHub App 未启用设备授权，请使用 GitHub CLI 验证。",
            "invalid_token": ("GitHub CLI 登录已失效，请运行 gh auth login 后重试。" if self.cli
                              else "GitHub 授权已失效，请重新验证。"),
            "cli_error": "请检查 GitHub CLI 登录状态和网络后重试。",
            "missing": "当前账号未查询到项目 Star。请核对登录账号后重新验证。",
            "denied": "已取消 GitHub 授权。",
            "permission": "GitHub 拒绝查询，请检查只读权限或稍后重试。",
            "expired": "设备码已过期，请重新验证。",
        }.get(status, "验证失败，请检查网络及 GitHub App 配置。")
        if self.from_studio and status == "unconfigured":
            message = ("Install GitHub CLI, run gh auth login and check again."
                       if i18n.get_language() == "en" else "请安装 GitHub CLI，运行 gh auth login 后重新检测。")
        self.note.setText(i18n.translate(message))
        self.adjustSize()


class ExtraTraders(Sheet):
    def __init__(self, parent, existing, extras, locked):
        super().__init__(parent, 548)
        t = i18n.translate
        self.existing = existing
        self.ids = extras
        self.body.addWidget(label(t("更多交易员"), "pageTitle"))
        hint = label(t("每行一位，粘贴币安带单主页或 ID。每轮最多同步三位，人数越多，同一位的更新间隔越长。"), "caption")
        hint.setWordWrap(True)
        self.body.addWidget(hint)
        if not parent.verified:
            extra = label(t("从第四位起需验证 GitHub Star。取消验证后可继续编辑。"), "caption")
            extra.setWordWrap(True)
            self.body.addWidget(extra)
        self.editor = QPlainTextEdit()
        self.editor.setPlaceholderText(t("链接或 ID"))
        self.editor.setPlainText("" if locked else "\n".join(extras))
        self.body.addWidget(self.editor)
        self.note = label("", "caption")
        self.note.setWordWrap(True)
        if locked:
            self.note.setText(t("新交易员可能缺少早期订单。暂停后可在「管理名单」中调整顺序或移除成员。"))
        self.body.addWidget(self.note)
        bar = QHBoxLayout()
        close = QPushButton(t("返回模拟跟单"))
        close.clicked.connect(self.reject)
        bar.addWidget(close)
        pick = QPushButton(t("榜单"))
        pick.clicked.connect(self.browse)
        bar.addWidget(pick)
        apply = QPushButton(t("应用名单"))
        apply.setProperty("role", "accent")
        apply.clicked.connect(self.submit)
        bar.addWidget(apply)
        self.body.addLayout(bar)

    def browse(self):
        owner = self.parentWidget().app
        if not owner._net_allowed or owner._offline:
            self.note.setText(i18n.translate("当前离线，无法读取公开数据。"))
            return
        from ui.lead_picker import LeadPicker
        picker = LeadPicker(self)
        i18n.set_text(picker.note, "仅填入模拟跟单名单，不会切换工作台的带单员。")
        if picker.exec() == QDialog.DialogCode.Accepted:
            self.editor.appendPlainText(picker.selected_id)
        picker.deleteLater()

    def submit(self):
        try:
            entries = [binance_id(s) for s in self.editor.toPlainText().splitlines() if s.strip()]
            ids = [*self.existing, *entries]
            if len(ids) != len(set(ids)) or EXAMPLE_PORTFOLIO_ID in ids:
                raise ValueError
        except ValueError:
            self.note.setText(i18n.translate("名单含重复或无效 ID，请核对后再试。"))
            return
        if len(ids) > 3 and not self.parentWidget().verify_star(self):
            return
        self.ids = entries
        self.accept()


class OrganizeTraders(Sheet):
    """Stage edits by ID. Cancel leaves the page and its saved history intact."""
    def __init__(self, parent):
        super().__init__(parent, 540)
        t = i18n.translate
        self.setWindowTitle(t("管理名单"))
        self.body.addWidget(label(self.windowTitle(), "pageTitle"))
        hint = label(t("按名单顺序分批同步。未验证时仅同步前三位，其他记录仍可查看。"), "caption")
        hint.setWordWrap(True)
        self.body.addWidget(hint)
        self.rows = QListWidget()
        self.rows.setMinimumHeight(210)
        self.rows.setObjectName("jumpResults")
        self.body.addWidget(self.rows)
        self.ids = [trial.pid for trial in parent.trials]
        self.names = {trial.pid: trial.name for trial in parent.trials}
        bar = QHBoxLayout()
        self.up = QPushButton(t("上移"))
        self.down = QPushButton(t("下移"))
        self.remove = QPushButton(t("移除所选"))
        self.remove.setProperty("role", "danger")
        self.up.clicked.connect(lambda: self.move_row(-1))
        self.down.clicked.connect(lambda: self.move_row(1))
        self.remove.clicked.connect(self.remove_row)
        close = QPushButton(t("取消"))
        close.clicked.connect(self.reject)
        apply = QPushButton(t("应用名单"))
        apply.setProperty("role", "accent")
        apply.clicked.connect(self.submit)
        for button in (self.up, self.down, self.remove, close, apply):
            if button is close:
                bar.addStretch()
            bar.addWidget(button)
            button.setAutoDefault(False)
        self.body.addLayout(bar)
        self.rows.currentRowChanged.connect(self.buttons)
        self.refresh(max(0, parent.current_index()))

    def refresh(self, index):
        self.rows.clear()
        for i, pid in enumerate(self.ids):
            name = self.names[pid]
            who = f"{name}  ·  {pid}" if name and name != pid else pid
            self.rows.addItem(f"{i+1:02d}    {who}")
            self.rows.item(i).setToolTip(who)
        self.rows.setCurrentRow(min(index, len(self.ids)-1))

    def buttons(self, index):
        self.up.setEnabled(index > 0)
        self.down.setEnabled(0 <= index < len(self.ids)-1)
        self.remove.setEnabled(index >= 0 and len(self.ids) > 1)

    def move_row(self, step):
        index = self.rows.currentRow()
        dest = index + step
        if index >= 0 and 0 <= dest < len(self.ids):
            self.ids[index], self.ids[dest] = self.ids[dest], self.ids[index]
            self.refresh(dest)

    def remove_row(self):
        index = self.rows.currentRow()
        if index >= 0 and len(self.ids) > 1:
            self.ids.pop(index)
            self.refresh(index)

    def submit(self):
        removed = len(self.names) - len(self.ids)
        if removed:
            prompt = i18n.translate("将永久删除 {count} 位交易员的本地模拟记录。其他交易员的记录会保留。继续吗？")
            answer = QMessageBox.question(self, self.windowTitle(), prompt.format(count=removed),
                                          QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer != QMessageBox.Yes:
                return
        self.accept()
