"""Time-scaled USDT account value, drawn from recorded snapshots only."""
import time
import i18n
from bisect import bisect_left
from math import isfinite
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget, QSizePolicy
from theme_qss import CURRENT, is_starlight


class EquityCurve(QWidget):
    def __init__(self, *, stepped=False, empty_hint="设置带单员并开始监控后，这里将显示账户净值变化。"):
        super().__init__()
        self.unit = "USDT"
        self.stepped = stepped
        self.empty_hint = empty_hint
        self._pts = []
        self._times = []
        self._hover = None
        # Let the chart yield space to taller platform fonts and position controls.
        # Even at this minimum the plot has 65 px for the 58 px hover card.
        self.setMinimumHeight(104)
        self.setMaximumHeight(440)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self.setAccessibleName("账户净值曲线，单位 USDT")
        self.setFocusPolicy(Qt.StrongFocus)

    def set_data(self, pts, tok=None):
        self._pts = sorted(((t, v) for t, v in pts if isfinite(t) and isfinite(v)), key=lambda pt: pt[0])
        self._times = [pt[0] for pt in self._pts]
        self._hover = None
        self.setCursor(Qt.CrossCursor if self._pts else Qt.ArrowCursor)
        self.update()

    def bounds(self):
        margin = 80
        if self._pts:
            margin = max(margin, 16 + max(len(f"{v:,.2f}") for v in self._range) * 7)
        return QRectF(self.rect()).adjusted(4, 12, -margin, -27)

    @property
    def _range(self):
        values = [v for _, v in self._pts]
        low, high = min(values), max(values)
        pad = max((high-low)*.1, .03) if high != low else max(abs(low)*.002, .05)
        return low-pad, high+pad

    def mouseMoveEvent(self, e):
        if not self._pts:
            return
        r = self.bounds()
        part = min(1, max(0, (e.position().x()-r.left()) / max(1, r.width())))
        span = self._times[-1]-self._times[0]
        if span:
            stamp = self._times[0]+part*span
            i = min(bisect_left(self._times, stamp), len(self._pts)-1)
            if i and stamp-self._times[i-1] < self._times[i]-stamp:
                i -= 1
        else:
            i = round(part*(len(self._pts)-1))
        if self._hover != i:
            self._hover = i
            self.update()

    def keyPressEvent(self, e):
        if self._pts and e.key() in (Qt.Key_Left, Qt.Key_Right):
            i = self._hover if self._hover is not None else len(self._pts)-1
            self._hover = min(len(self._pts)-1, max(0, i + (1 if e.key() == Qt.Key_Right else -1)))
            self.update()
        else:
            super().keyPressEvent(e)

    def leaveEvent(self, e):
        self._hover = None
        self.update()

    def focusOutEvent(self, e):
        self._hover = None
        self.update()
        super().focusOutEvent(e)

    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.Antialiasing)
            self._draw(painter)
        finally:
            painter.end()

    def _draw(self, p):
        rect = self.bounds()
        if rect.width() <= 0 or rect.height() <= 0:
            return
        night = is_starlight()
        grid = QColor(CURRENT["BORDER"])
        if night:
            grid.setAlpha(155)
        ink = QColor(CURRENT["INK"])
        faint = QColor(CURRENT["FAINT"])
        axis = QFont("Consolas")
        axis.setPixelSize(12)
        p.setFont(axis)
        if not self._pts:
            from ui.navigation import draw_symbol
            x, y = self.width()/2, self.height()/2
            p.save()
            p.translate(x-17, y-40)
            p.scale(1.4, 1.4)
            draw_symbol(p, "equity", CURRENT["FAINT"])
            p.restore()
            p.setFont(self.font())
            p.setPen(QColor(CURRENT["TEXT"]))
            p.drawText(QRectF(0, y, self.width(), 20), Qt.AlignCenter, i18n.translate("暂无净值记录"))
            p.setPen(faint)
            p.drawText(QRectF(0, y+24, self.width(), 20), Qt.AlignCenter,
                       i18n.translate(self.empty_hint))
            return
        lo, hi = self._range
        n = len(self._pts)
        start, end = self._times[0], self._times[-1]
        def point(i):
            t, v = self._pts[i]
            frac = (t-start)/(end-start) if end>start else (i/(n-1) if n>1 else .5)
            return QPointF(rect.left()+frac*rect.width(), rect.bottom()-(v-lo)/(hi-lo)*rect.height())

        levels = 4 if rect.height() >= 140 else 3
        for i in range(levels+1):
            part = i/levels
            y = rect.top()+rect.height()*part
            p.setPen(QPen(grid, 1, Qt.SolidLine if night else Qt.DashLine))
            p.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            p.setPen(faint)
            p.drawText(QRectF(rect.right()+5, y-10, self.width()-rect.right()-6, 20),
                       Qt.AlignRight | Qt.AlignVCenter, f"{hi-part*(hi-lo):,.2f}")
        fmt = "%m/%d" if end-start >= 6*86400 else "%m/%d %H:%M" if end-start >= 86400 else "%H:%M:%S"
        # Edge labels are anchored inside the plot, while interior labels are centered.
        label_width = p.fontMetrics().horizontalAdvance(time.strftime(fmt, time.localtime(0))) + 6
        count = min(8, max(1, int(rect.width() / (1.5 * label_width + 12)) + 1)) if end > start else 1
        if fmt == "%m/%d":
            count = min(count, 1 + int((end-start) / 86400))
        for i in range(count):
            frac = i/(count-1) if count > 1 else .5
            x = rect.left()+frac*rect.width()
            x = max(rect.left(), min(rect.right()-label_width, x-label_width/2))
            stamp = start+(end-start)*frac
            if stamp > 0:
                align = Qt.AlignHCenter
                if count>1 and i in (0, count-1):
                    align = Qt.AlignLeft if i==0 else Qt.AlignRight
                p.drawText(QRectF(x, rect.bottom()+6, label_width, 20), align | Qt.AlignVCenter,
                           time.strftime(fmt, time.localtime(stamp)))
        path = QPainterPath(point(0))
        for i in range(1, n):
            pt = point(i)
            if self.stepped:
                path.lineTo(pt.x(), path.currentPosition().y())
            path.lineTo(pt)
        if n>1:
            fill = QPainterPath(path)
            fill.lineTo(rect.bottomRight())
            fill.lineTo(rect.bottomLeft())
            fill.closeSubpath()
            gradient = QLinearGradient(0, rect.top(), 0, rect.bottom())
            for part, alpha in [(0, 68), (.5, 30), (1, 0)]:
                color = QColor("#828CFF" if night else CURRENT["ACCENT"])
                color.setAlpha(alpha)
                gradient.setColorAt(part, color)
            p.fillPath(fill, gradient)
            pen = QPen(ink, 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            if night:
                light = QLinearGradient(rect.topLeft(), rect.topRight())
                light.setColorAt(0, QColor("#988BFF"))
                light.setColorAt(.55, QColor("#94ADFF"))
                light.setColorAt(1, QColor("#8DE2FF"))
                pen.setBrush(light)
            p.setPen(pen)
            p.drawPath(path)
        i = self._hover if self._hover is not None else n-1
        hit = point(i)
        if self._hover is not None:
            p.setPen(QPen(faint, 1, Qt.DashLine))
            p.drawLine(QPointF(hit.x(), rect.top()), QPointF(hit.x(), rect.bottom()))
            p.drawLine(QPointF(rect.left(), hit.y()), QPointF(rect.right(), hit.y()))
        marker = QColor("#A1E5FF") if night and self._hover is None else ink
        halo = QColor(marker)
        halo.setAlpha(44)
        p.setPen(Qt.NoPen)
        p.setBrush(halo)
        p.drawEllipse(hit, 7, 7)
        p.setBrush(marker)
        p.drawEllipse(hit, 3.3, 3.3)
        if self._hover is not None:
            t, value = self._pts[i]
            width = 174
            x = hit.x()+14 if hit.x()+width+14 < rect.right() else hit.x()-width-14
            y = max(rect.top(), min(rect.bottom()-58, hit.y()-29))
            tip = QRectF(x, y, width, 58)
            p.setPen(QPen(QColor(CURRENT["HOVER"]), 1))
            p.setBrush(QColor(CURRENT["SIDE"]))
            p.drawRoundedRect(tip, 6, 6)
            p.setPen(faint)
            p.drawText(tip.adjusted(12, 7, -8, -30), Qt.AlignLeft | Qt.AlignVCenter,
                       time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t)) if t else "—")
            p.setPen(ink)
            axis.setPixelSize(15)
            axis.setBold(True)
            p.setFont(axis)
            p.drawText(tip.adjusted(12, 26, -8, -5), Qt.AlignLeft | Qt.AlignVCenter, f"{value:,.2f} {self.unit}")
