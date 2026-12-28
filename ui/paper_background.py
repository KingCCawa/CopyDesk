"""Present one paper session in the public tab or a non-modal account-side window."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

import i18n
from simulation.paper_sync import eligible
from ui.widgets import card, label, repolish


class PaperBackground(QWidget):
    def __init__(self, app, open_public):
        super().__init__()
        self.app = app
        self.page = app.trial_page
        self.open_public = open_public
        self.embedded = True
        self.dialog = None
        wrapper = QVBoxLayout(self)
        wrapper.setContentsMargins(0, 0, 0, 0)
        panel, column = card(18)
        wrapper.addWidget(panel)
        header = QHBoxLayout()
        header.setSpacing(10)
        header.addWidget(label("后台模拟跟单", "h2"))
        header.addStretch()
        self.state = label("", "section")
        self.state.setProperty("keepNativeLanguage", True)
        header.addWidget(self.state)
        column.addLayout(header)
        column.addSpacing(8)
        note = label("切换执行环境或关闭模拟窗口后仍会同步。退出软件后停止，重启需手动继续。", "help")
        note.setWordWrap(True)
        column.addWidget(note)
        column.addSpacing(12)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.details = label("", "caption")
        self.details.setWordWrap(True)
        self.details.setProperty("keepNativeLanguage", True)
        buttons.addWidget(self.details, 1)
        self.pause = QPushButton()
        self.pause.clicked.connect(self.toggle)
        buttons.addWidget(self.pause)
        self.open = QPushButton()
        self.open.clicked.connect(self.show_session)
        buttons.addWidget(self.open)
        column.addLayout(buttons)
        self.page.session_changed.connect(self.refresh)
        self.refresh()

    def set_embedded(self, embedded):
        self.embedded = embedded
        if embedded:
            self.close_window()
        self.refresh()

    def close_window(self):
        if self.dialog and self.dialog.isVisible():
            self.dialog.close()

    def refresh(self):
        page = self.page
        en = i18n.get_language() == "en"
        i18n.set_text(self.open, "打开模拟跟单" if self.embedded else "打开独立窗口")
        i18n.set_text(self.pause, "暂停模拟" if page.running else "继续模拟")
        self.pause.setVisible(bool(page.trials))
        if self.dialog:
            self.dialog.setWindowTitle("CopyDesk · " + i18n.translate("模拟跟单"))
        self.state.setText(page.status.text() if page.trials else ("Not started" if en else "未开始"))
        total = len(page.trials)
        active = len(eligible(page.trials, page.verified)) if page.running else 0
        text = f"Syncing {active} / {total}" if en else f"同步人数  {active} / {total}"
        if page.errors:
            text += ("  ·  Sync issues " if en else "  ·  同步异常 ") + str(len(page.errors))
        warning = not page.storage_warning.isHidden()
        if warning:
            text = "Check local storage" if en else "请检查模拟记录的保存状态"
        self.details.setText(text)
        state = "danger" if warning or page.errors else "idle"
        if self.details.property("state") != state:
            self.details.setProperty("state", state)
            repolish(self.details)

    def toggle(self):
        if self.page.trials:
            was_running = self.page.running
            self.page.toggle()
            if not was_running and not self.page.running:
                self.details.setText(self.page.note.text())

    def show_session(self):
        if self.embedded:
            self.open_public()
            return
        if self.dialog is None:
            self.dialog = QDialog(self.app)
            self.dialog.setWindowModality(Qt.NonModal)
            screen = self.app.screen().availableGeometry()
            self.dialog.resize(min(1040, screen.width() - 48), min(720, screen.height() - 72))
            self.dialog.finished.connect(self.restore_view)
            layout = QVBoxLayout(self.dialog)
            layout.setContentsMargins(16, 16, 16, 16)
            self.refresh()
        if not self.dialog.isVisible():
            self.dialog.layout().addWidget(self.page)
            self.page.show()
        self.dialog.showNormal()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def restore_view(self):
        self.app.paper_host.layout().addWidget(self.page)
        self.page.show()
