"""Frameless top-level surface. Coordinates and corner radii are logical pixels."""
from PySide6.QtCore import QEvent, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QMainWindow

from theme_qss import CURRENT


class TerminalWindow(QMainWindow):
    radius = 18

    def __init__(self):
        super().__init__()
        self.setObjectName("terminalWindow")
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        # This must precede native handle creation. Keep the four arcs transparent
        # even on systems that don't round frameless windows through DWM.
        self.setAttribute(Qt.WA_TranslucentBackground)
        self._sync_frame()

    def square_frame(self):
        return self.isMaximized() or self.isFullScreen()

    def _sync_frame(self):
        edge = 0 if self.square_frame() else 1
        self.setContentsMargins(edge, edge, edge, edge)
        self.update()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange:
            self._sync_frame()

    def paintEvent(self, event):
        # The central widget, title bar and status bar leave the background to
        # this single surface, so no opaque child can square off its corners.
        if not hasattr(self, "titlebar"):
            return
        with QPainter(self) as painter:
            painter.setCompositionMode(QPainter.CompositionMode_Source)
            painter.fillRect(event.rect(), Qt.transparent)
            painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
            top = self.titlebar.height() + self.contentsMargins().top()
            fill = QLinearGradient(0, 0, 0, top)
            fill.setColorAt(0, QColor(CURRENT["SIDE"]))
            fill.setColorAt(1 - .01 / top, QColor(CURRENT["SIDE"]))
            fill.setColorAt(1, QColor(CURRENT["BG"]))
            if self.square_frame():
                # Fractional scaling can round half a device pixel outwards.
                # Fill through the last physical pixel, clipped by the paint device.
                painter.fillRect(self.rect().adjusted(0, 0, 1, 1), fill)
                return
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(QPen(QColor(CURRENT["BORDER"]), 1.0))
            painter.setBrush(fill)
            rect = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
            painter.drawRoundedRect(rect, self.radius, self.radius)
