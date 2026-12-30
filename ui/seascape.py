"""Paint the Star Sea illustration only in the margins of the data views."""
from functools import lru_cache

from PySide6.QtCore import QEvent, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QImage
from PySide6.QtWidgets import QFrame

from core.desktop import PROJECT
from theme_qss import CURRENT, is_starlight


@lru_cache(maxsize=1)
def _panorama():
    return QImage(str(PROJECT / "desktop/star-sea.jpg"))


def coast(p, rect, base, *, left=.28, right=0, fade=.22, shore=False):
    """Fit the panorama without distorting the lighthouse or stretching the waves."""
    if rect.width() < 48 or rect.height() < 20:
        return
    image = _panorama()
    if image.isNull():
        return
    p.save()
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.setClipRect(rect, Qt.IntersectClip)
    scale = max(rect.width()/image.width(), rect.height()/image.height())
    sw, sh = rect.width()/scale, rect.height()/scale
    x = (.26 if shore else .66) * (image.width()-sw)
    y = (.6 if shore else .51) * (image.height()-sh)
    p.drawImage(rect, image, QRectF(x, y, sw, sh))
    dark = QColor(base)
    clear = QColor(base)
    clear.setAlpha(0)
    if left or right:
        veil = QLinearGradient(rect.topLeft(), rect.topRight())
        veil.setColorAt(0, dark if left else clear)
        veil.setColorAt(left, clear)
        veil.setColorAt(1-right, clear)
        veil.setColorAt(1, dark if right else clear)
        p.fillRect(rect, veil)
    if fade:
        mist = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        mist.setColorAt(0, dark if shore else clear)
        mist.setColorAt(fade if shore else 1-fade, clear)
        mist.setColorAt(1, clear if shore else dark)
        p.fillRect(rect, mist)
    p.restore()


class SeaPanel(QFrame):
    """Paint only the gap between the balance and the period picker."""
    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        self.balance = self.periods = None

    def anchor(self, balance, periods):
        self.balance, self.periods = balance, periods

    def event(self, event):
        # A new balance can change the space available without resizing the frame.
        if event.type() == QEvent.LayoutRequest and is_starlight():
            self.update()
        return super().event(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if not is_starlight() or self.balance is None:
            return
        value = self.balance
        left = value.x() + max(125, value.fontMetrics().horizontalAdvance(value.text()))
        height = self.periods.geometry().bottom() + 28
        width = min(self.periods.geometry().left() - left + 18, 5.2*height)
        if width >= 1.6*height:
            with QPainter(self) as p:
                coast(p, QRectF(left, 1, width, height), CURRENT["PANEL"], left=.26, right=.23, fade=.31)


class SeaMargin(QFrame):
    """A flexible spacer that yields to the four account values on small screens."""
    def paintEvent(self, event):
        if not is_starlight() or self.width() < 88:
            return
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            w, h = self.width(), self.height()
            clip = QPainterPath()
            clip.addRoundedRect(QRectF(-12, 0, w+12, h), 10, 10)
            p.setClipPath(clip)
            width = min(w, h*5.5)
            coast(p, QRectF(w-width, 0, width, h), CURRENT["PANEL"], left=.35, fade=0)
