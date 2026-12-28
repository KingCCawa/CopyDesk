"""Shared, keyboard-dismissable panels for the desktop."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QDialog, QFrame, QGraphicsDropShadowEffect, QVBoxLayout

from ui.widgets import card


class Sheet(QDialog):
    def __init__(self, parent, width):
        super().__init__(parent, Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedWidth(width)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 22)
        box, self.body = card(22)
        box.setObjectName("sheet")
        shadow = QGraphicsDropShadowEffect(box)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 5)
        shadow.setColor(QColor(0, 0, 0, 85))
        box.setGraphicsEffect(shadow)
        outer.addWidget(box)
        self.body.setSpacing(12)
        self.shade = None

    def showEvent(self, event):
        super().showEvent(event)
        if self.shade is None and self.parentWidget() and self.isModal():
            self.shade = QFrame(self.parentWidget())
            self.shade.setObjectName("dialogShade")
            self.shade.setGeometry(self.parentWidget().rect())
            self.shade.show()
            self.shade.raise_()

    def hideEvent(self, event):
        if self.shade is not None:
            self.shade.hide()
            self.shade.deleteLater()
            self.shade = None
        super().hideEvent(event)
