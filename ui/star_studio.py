"""Session-only desktop appearance. The trial page owns the single Star check."""
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QPainterPath, QShortcut, QRadialGradient
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget

import i18n
from theme_qss import CURRENT, is_starlight
from ui.navigation import icon
from ui.sheet import Sheet
from ui.star_art import sky, sparkle
from ui.widgets import CheckBox, ComboBox, label


def studio_for(widget):
    # The paper page can also be reparented into the non-modal background window.
    while widget is not None:
        studio = getattr(widget, "studio", None)
        if isinstance(studio, Studio):
            return studio if studio.verified else None
        widget = widget.parentWidget()
    return None


class CardOptions(QWidget):
    """Share only styling choices across previews, never report data."""
    def __init__(self, studio, en, changed):
        super().__init__()
        self.studio = studio
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        name = "Card style" if en else "分享卡样式"
        row.addWidget(label(name, "caption"))
        self.styles = ComboBox()
        self.styles.setAccessibleName(name)
        for title, key in (("Classic" if en else "经典", "classic"),
                           ("Starlight" if en else "星夜", "starlight"),
                           ("Aurora" if en else "极光", "aurora")):
            self.styles.addItem(title, key)
        self.styles.setCurrentIndex(self.styles.findData(studio.skin))
        self.styles.setMinimumWidth(102)
        row.addWidget(self.styles)
        self.stars = CheckBox("Constellation" if en else "星座装饰")
        self.stars.setChecked(studio.stars)
        self.stars.setEnabled(studio.skin != "classic")
        row.addWidget(self.stars)
        self.dates = CheckBox("Date only" if en else "仅日期")
        self.dates.setChecked(studio.dates_only)
        self.dates.setToolTip("Hide the time of day in the image." if en else "图片中只显示日期，隐藏具体时刻。")
        row.addWidget(self.dates)
        row.addStretch()

        def update_choice():
            studio.skin = self.styles.currentData()
            studio.stars = self.stars.isChecked()
            studio.dates_only = self.dates.isChecked()
            self.stars.setEnabled(studio.skin != "classic")
            changed()

        self.styles.currentIndexChanged.connect(update_choice)
        self.stars.toggled.connect(update_choice)
        self.dates.toggled.connect(update_choice)


class Banner(QWidget):
    def __init__(self, en):
        super().__init__()
        self.en = en
        self.skin = "starlight"
        self.stars = True
        self.setFixedHeight(106)

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            rect = QRectF(self.rect())
            clip = QPainterPath()
            clip.addRoundedRect(rect, 14, 14)
            p.setClipPath(clip)
            sky(p, rect, self.skin, self.stars)
            font = QFont(self.font())
            font.setPixelSize(12)
            font.setLetterSpacing(QFont.AbsoluteSpacing, 2.3)
            font.setBold(True)
            p.setFont(font)
            p.setPen(QColor("#B7D7FF"))
            p.drawText(20, 34, "COPYDESK  /  STAR")
            font.setLetterSpacing(QFont.AbsoluteSpacing, 0)
            font.setPixelSize(25)
            p.setFont(font)
            p.setPen(QColor("#EEF4FF"))
            p.drawText(19, 78, "Starlight Studio" if self.en else "星夜工作室")


class NightRibbon(QWidget):
    """Decorate only unused title-bar space, leaving the drag surface intact."""
    def __init__(self):
        super().__init__()
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def paintEvent(self, event):
        if not is_starlight() or self.width() < 96:
            return
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.translate(self.width()/2, self.height()/2)
            # A single crescent, with enough negative space to keep the drag area quiet.
            p.save()
            p.scale(min(self.width()/52, 6), 1)
            glow = QRadialGradient(0, 0, min(25, self.height()/2))
            glow.setColorAt(0, QColor(120, 132, 255, 55))
            glow.setColorAt(1, QColor(100, 118, 255, 0))
            p.fillRect(QRectF(-25, -25, 50, 50), glow)
            p.restore()
            moon, shadow = QPainterPath(), QPainterPath()
            moon.addEllipse(QPointF(0, 0), 9, 9)
            shadow.addEllipse(QPointF(4, -3), 8.5, 8.5)
            p.fillPath(moon.subtracted(shadow), QColor("#FFF0CF"))
            p.setPen(Qt.NoPen)
            for x, y, size in ((-124, -3, .7), (-96, 8, 1), (-77, -10, .8), (-54, 3, 2.8),
                               (-31, -8, .9), (-22, 7, .7), (10, -6, 3.1), (33, 6, 1),
                               (58, -9, .8), (74, 4, 2.2), (100, -4, .8), (119, 8, .7)):
                if abs(x) + size >= self.width()/2:
                    continue
                if size > 1:
                    sparkle(p, x, y, size, "#E2E6FF")
                else:
                    p.setBrush(QColor(181, 194, 255, 150))
                    p.drawEllipse(QPointF(x, y), size, size)


class Studio:
    def __init__(self, app):
        self.app = app
        self.focused = False
        self.skin = "classic"
        self.stars = True
        self.dates_only = False
        self.button = QPushButton()
        self.button.setFixedWidth(32)
        self.button.setObjectName("textAction")
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.clicked.connect(self.open)
        self.shortcut = QShortcut(QKeySequence("F11"), app, activated=self.toggle_focus)

    @property
    def verified(self):
        return self.app.trial_page.verified

    def card_settings(self):
        if not self.verified:
            return {}
        return dict(skin=self.skin, stars=self.stars, dates_only=self.dates_only)

    def sync(self):
        en = i18n.get_language() == "en"
        caption = ("Exit focus · F11" if en else "退出专注看盘 · F11") if self.focused else (
            "Starlight Studio · GitHub Star" if en else "星夜工作室 · GitHub Star")
        self.button.setIcon(icon("focus" if self.focused else "spark",
                                 CURRENT["INK" if self.verified else "MUTED"]))
        self.button.setAccessibleName(caption)
        self.button.setToolTip(caption)

    def set_night(self, enabled):
        if enabled and not self.verified:
            return
        app = self.app
        app.theme.apply("starlight" if enabled else app.cfg["theme"])
        app._recolor()
        app._sync_theme_button()
        app.update()

    def toggle_focus(self):
        if not self.verified and not self.focused:
            self.open()
            return
        app = self.app
        widgets = (app.navigation, app.okx_page.navigation, app.parameter_panel, app.terminal.toggle)
        # Move the original controls. Never duplicate handlers or lose a stop action.
        actions = app.parameter_actions if self.focused else app.focus_actions
        for control in (app.poll_btn, app.follow_btn):
            hidden = control.isHidden()
            actions.addWidget(control)
            control.setHidden(hidden)
        if not self.focused:
            self.was_hidden = tuple(w.isHidden() for w in widgets)
            for widget in widgets:
                widget.hide()
        else:
            for widget, hidden in zip(widgets, self.was_hidden):
                widget.setHidden(hidden)
        self.focused = not self.focused
        self.sync()

    def open(self):
        if self.focused:
            self.toggle_focus()
            return
        sheet = StudioSheet(self)
        sheet.exec()
        sheet.deleteLater()


class StudioSheet(Sheet):
    def __init__(self, studio):
        super().__init__(studio.app, 510)
        self.studio = studio
        self.en = en = i18n.get_language() == "en"
        self.setWindowTitle("Starlight Studio" if en else "星夜工作室")
        self.banner = Banner(en)
        self.body.addWidget(self.banner)
        self.status = label("", "caption")
        self.status.setWordWrap(True)
        self.body.addWidget(self.status)
        self.night = CheckBox("Starlight theme" if en else "使用星夜主题")
        self.night.setChecked(studio.app.theme.current == "starlight")
        self.night.toggled.connect(studio.set_night)
        self.body.addWidget(self.night)
        self.cards = CardOptions(studio, en, self.update_banner)
        self.update_banner()
        self.body.addWidget(self.cards)
        self.focus = QPushButton("Enter focus mode    F11" if en else "专注看盘    F11")
        self.focus.clicked.connect(self.enter_focus)
        self.body.addWidget(self.focus)
        hint = label("Use Ctrl+K to navigate in focus mode and F11 to exit. "
                     "Theme and card choices last until you quit." if en else
                     "专注模式收起导航和参数，按 Ctrl+K 切换页面，按 F11 退出。主题和分享卡样式仅在本次启动有效。", "caption")
        hint.setWordWrap(True)
        self.body.addWidget(hint)
        row = QHBoxLayout()
        self.body.addLayout(row)
        self.reset = QPushButton("Restore defaults" if en else "恢复默认")
        self.reset.clicked.connect(self.restore)
        row.addWidget(self.reset)
        row.addStretch()
        close = QPushButton("Done" if en else "完成")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        self.verify = QPushButton("Verify GitHub Star" if en else "验证 GitHub Star")
        self.verify.setProperty("role", "accent")
        self.verify.clicked.connect(self.check)
        row.addWidget(self.verify)
        self.refresh()

    def refresh(self):
        app = self.studio.app
        verified = self.studio.verified
        offline = app._offline or not app._net_allowed
        for item in (self.night, self.cards, self.focus):
            item.setEnabled(verified)
        self.verify.setVisible(not verified)
        self.verify.setEnabled(not offline)
        self.reset.setVisible(verified)
        if verified:
            message = "GitHub Star verified for this session." if self.en else "本次启动已验证 GitHub Star。"
        elif offline:
            message = ("Offline. Reconnect to verify your Star. Standard themes remain available."
                       if self.en else "当前离线，联网后可验证 Star。普通主题仍可使用。")
        else:
            message = ("Verify your Star to use these options. Read-only check. No token is saved."
                       if self.en else "验证项目 Star 后可使用以下选项。仅读取状态，不会代点或保存令牌。")
        self.status.setText(message)

    def check(self):
        self.studio.app.trial_page.verify_star(self)
        self.refresh()

    def update_banner(self):
        self.banner.skin = "aurora" if self.studio.skin == "aurora" else "starlight"
        self.banner.stars = self.studio.skin == "classic" or self.studio.stars
        self.banner.update()

    def restore(self):
        self.night.setChecked(False)
        self.cards.styles.setCurrentIndex(0)
        self.cards.stars.setChecked(True)
        self.cards.dates.setChecked(False)

    def enter_focus(self):
        self.accept()
        self.studio.toggle_focus()
