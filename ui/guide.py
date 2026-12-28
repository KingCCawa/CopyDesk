"""Offline help. This window has no dependency on a broker or account."""
from pathlib import Path
import platform

from PySide6.QtCore import QSize, Qt, QUrl, qVersion
from PySide6.QtGui import QDesktopServices, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QHBoxLayout, QPushButton,
                               QScrollArea, QTabBar, QVBoxLayout, QWidget)

from core import desktop
from core.version import VERSION
from core.guide_assets import PAGES
from ui.widgets import label


IMAGES = Path(__file__).resolve().parents[1] / "docs"
REPOSITORY = "https://github.com/KingCCawa/CopyDesk"
RELEASES = REPOSITORY + "/releases/latest"


def system_info():
    # Explicit allowlist. Do not include hostnames, account state, paths, logs or environment.
    return "\n".join((f"CopyDesk {VERSION}", f"OS {platform.system()} {platform.machine()}",
                      f"Qt {qVersion()}", "Installed" if desktop.FROZEN else "Source"))


class Preview(QWidget):
    def __init__(self):
        super().__init__()
        self.image = QPixmap()

    def paintEvent(self, event):
        if self.image.isNull():
            return
        size = self.image.size().scaled(self.size(), Qt.KeepAspectRatio)
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            painter.drawPixmap((self.width() - size.width()) // 2, (self.height() - size.height()) // 2,
                               size.width(), size.height(), self.image)


class Guide(QDialog):
    def __init__(self, parent, language, market):
        super().__init__(parent)
        self.setWindowTitle("CopyDesk")
        bounds = self.screen().availableGeometry()
        self.resize(min(944, bounds.width()-48), min(788, bounds.height()-64))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)
        header = QHBoxLayout()
        self.title = label("", "h1")
        header.addWidget(self.title)
        header.addStretch()
        self.star = QPushButton()
        self.star.setAutoDefault(False)
        self.star.setCursor(Qt.PointingHandCursor)
        self.star.setToolTip(REPOSITORY)
        self.star.clicked.connect(lambda: self._open(QUrl(REPOSITORY)))
        header.addWidget(self.star)
        header.addWidget(label("CopyDesk   v" + VERSION, "caption"))
        layout.addLayout(header)
        tools = QHBoxLayout()
        self.tabs = QTabBar()
        self.tabs.setUsesScrollButtons(True)
        for _ in PAGES:
            self.tabs.addTab("")
        self.tabs.setCurrentIndex(market)
        tools.addWidget(self.tabs, 1)
        self.zoom = QPushButton()
        self.zoom.setCheckable(True)
        tools.addWidget(self.zoom)
        layout.addLayout(tools)
        self.hint = label("", "caption")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        self.area = QScrollArea()
        self.area.setFrameShape(QFrame.NoFrame)
        self.area.setWidgetResizable(True)
        self.preview = Preview()
        self.area.setWidget(self.preview)
        layout.addWidget(self.area, 1)
        self.status = label("", "caption")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        self.folder_btn = QPushButton()
        self.copy = QPushButton()
        self.releases = QPushButton()
        self.close_btn = QPushButton()
        self.close_btn.setProperty("role", "accent")
        for button in (self.folder_btn, self.copy, self.releases, self.close_btn):
            button.setAutoDefault(False)
            actions.addWidget(button)
        actions.insertStretch(3)
        layout.addLayout(actions)
        self.tabs.currentChanged.connect(self._load)
        self.zoom.toggled.connect(self._fit)
        self.copy.clicked.connect(self._copy)
        self.folder_btn.clicked.connect(lambda: self._open(QUrl.fromLocalFile(str(desktop.DATA))))
        self.releases.clicked.connect(lambda: self._open(QUrl(RELEASES)))
        self.close_btn.clicked.connect(self.close)
        self.localize(language)

    def localize(self, language):
        self.english = language == "en"
        for i, (_, zh, en, *_) in enumerate(PAGES):
            self.tabs.setTabText(i, self._text(zh, en))
        self.title.setText(self._text("离线使用指南", "Offline guide"))
        self.star.setText(self._text("去 GitHub 点 Star ↗", "Star on GitHub ↗"))
        self.folder_btn.setText(self._text("打开数据目录", "Data folder"))
        self.copy.setText(self._text("复制版本信息", "Copy system info"))
        self.copy.setToolTip(system_info())
        self.releases.setText(self._text("查看最新版本 ↗", "Latest release ↗"))
        self.close_btn.setText(self._text("关闭", "Close"))
        self._load()

    def _text(self, zh, en):
        return en if self.english else zh

    def _load(self):
        stem, _, _, zh, en = PAGES[self.tabs.currentIndex()]
        self.hint.setText(self._text(zh, en))
        self.preview.image = QPixmap(str(IMAGES / (stem + self._text(".png", "-en.png"))))
        available = not self.preview.image.isNull()
        self.area.setVisible(available)
        self.zoom.setEnabled(available)
        self.zoom.setChecked(False)
        self._fit()
        self.preview.update()
        self.status.setText(self._text("离线示例 · 数据目录含个人资料，请勿分享。",
                                       "Offline example · Keep your data folder private.")
                            if available else self._text("本地截图缺失，请重新安装或查看发布页。",
                                                         "Image unavailable. Reinstall or see the release page."))

    def _fit(self):
        big = self.zoom.isChecked()
        self.preview.setMinimumSize(self.preview.image.size() if big else QSize(0, 0))
        self.zoom.setText(self._text("适应窗口", "Fit window") if big else "100%")
        for bar in (self.area.horizontalScrollBar(), self.area.verticalScrollBar()):
            bar.setValue(0)

    def _copy(self):
        QApplication.clipboard().setText(system_info())
        self.status.setText(self._text("已复制版本和系统类型，不含账户信息。",
                                       "Copied version and system details. No account information included."))

    def _open(self, url):
        if not QDesktopServices.openUrl(url):
            self.status.setText(self._text("无法打开，请检查默认应用。", "Could not open. Check your default apps."))
