"""Optional first-run introduction. Opening the repository requires an explicit click."""
from PySide6.QtCore import QSignalBlocker, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QPushButton

import i18n
from theme_qss import CURRENT
from ui.guide import REPOSITORY
from ui.navigation import icon
from ui.segments import Segments
from ui.sheet import Sheet
from ui.widgets import card, label


class Welcome(Sheet):
    def __init__(self, parent):
        super().__init__(parent, 508)
        self.setWindowTitle("CopyDesk")
        self.body.setSpacing(16)
        top = QHBoxLayout()
        logo = label()
        logo.setPixmap(parent.windowIcon().pixmap(44, 44))
        top.addWidget(logo)
        top.addSpacing(6)
        self.title = label("", "pageTitle")
        top.addWidget(self.title)
        top.addStretch()
        self.body.addLayout(top)
        preference = QHBoxLayout()
        self.language_title = label("", "section")
        preference.addWidget(self.language_title)
        preference.addStretch()
        self.language = Segments([("简体中文", "zh"), ("English", "en")], compact=True)
        self.language.setProperty("keepNativeLanguage", True)
        self.language.setFixedWidth(192)
        self.language.setProperty("welcomeLanguage", True)
        self.language.currentIndexChanged.connect(self._switch)
        for button in self.language.findChildren(QPushButton):
            button.setProperty("keepNativeLanguage", True)
            button.setAutoDefault(False)
        preference.addWidget(self.language)
        self.body.addLayout(preference)
        self.intro = label()
        self.intro.setWordWrap(True)
        self.body.addWidget(self.intro)

        box, content = card(16)
        box.setObjectName("starInvite")
        content.setSpacing(8)
        row = QHBoxLayout()
        mark = label()
        mark.setPixmap(icon("star", CURRENT["INK"]).pixmap(22, 22))
        row.addWidget(mark)
        row.addSpacing(3)
        self.invite = label("", "h2")
        row.addWidget(self.invite, 1)
        content.addLayout(row)
        self.hint = label("", "caption")
        self.hint.setWordWrap(True)
        content.addWidget(self.hint)
        self.star = QPushButton()
        self.star.setObjectName("starButton")
        self.star.setToolTip(REPOSITORY)
        self.star.clicked.connect(self._open_repo)
        content.addWidget(self.star)
        self.fallback = label(REPOSITORY, "caption")
        self.fallback.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        self.fallback.hide()
        content.addWidget(self.fallback)
        self.body.addWidget(box)

        actions = QHBoxLayout()
        self.guide = QPushButton()
        self.guide.clicked.connect(self._guide)
        self.enter = QPushButton()
        self.enter.setProperty("role", "accent")
        self.enter.clicked.connect(self.accept)
        actions.addWidget(self.guide, 1)
        actions.addWidget(self.enter, 2)
        self.body.addLayout(actions)
        for button in (self.star, self.guide, self.enter):
            button.setAutoDefault(False)
            button.setCursor(Qt.PointingHandCursor)
        self.enter.setDefault(True)
        self.enter.setFocus()
        self._localize()

    def _localize(self):
        en = i18n.get_language() == "en"
        self.language_title.setText("Workspace language" if en else "工作台语言")
        self.language.setAccessibleName(self.language_title.text())
        with QSignalBlocker(self.language):
            self.language.setCurrentIndex(1 if en else 0)
        self.title.setText("Welcome to CopyDesk" if en else "欢迎使用 CopyDesk")
        self.intro.setText(
            "Explore Binance paper copy trading or public OKX positions. "
            "You can try both without an API key." if en else
            "无需 API Key 就能开始。在币安体验模拟跟单，\n或在 OKX 查看带单员的公开仓位。")
        self.invite.setText("Support CopyDesk on GitHub" if en else "给 CopyDesk 点个 Star")
        self.hint.setText(
            "If CopyDesk helps you, select Star at the top of the project page. "
            "It helps others find the project." if en else
            "如果 CopyDesk 对你有帮助，欢迎在项目页右上角点一下 Star，让更多人发现这个开源项目。")
        self.star.setText("Open GitHub ↗" if en else "前往 GitHub ↗")
        self.guide.setText("Offline guide" if en else "查看入门指南")
        self.enter.setText("Open workspace" if en else "进入工作台")
        if not self.fallback.isHidden():
            self.hint.setText("Couldn’t open your browser. Copy this link instead." if en else
                              "无法打开浏览器，请复制下方链接。")
        self.adjustSize()

    def _switch(self, _index):
        self.parentWidget()._switch_language(self.language.currentData())
        # Reflect the actual workspace language even if saving the preference failed.
        self._localize()

    def _open_repo(self):
        if QDesktopServices.openUrl(QUrl(REPOSITORY)):
            self.accept()
        else:
            self.fallback.show()
            self._localize()

    def _guide(self):
        self.accept()
        self.parentWidget()._show_guide()
