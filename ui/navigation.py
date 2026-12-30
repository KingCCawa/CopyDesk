"""Vector navigation for the desktop terminal."""
from PySide6.QtCore import QPointF, QRectF, Qt, QSize
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QIcon, QPixmap
from PySide6.QtWidgets import QFrame, QPushButton, QVBoxLayout, QWidget
from theme_qss import CURRENT, is_starlight
from ui.widgets import label, hline
from ui.seascape import coast


def draw_symbol(p, name, color):
    p.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor(color), 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)

    def line(*coords):
        path = QPainterPath(QPointF(*coords[:2]))
        for i in range(2, len(coords), 2):
            path.lineTo(*coords[i:i+2])
        p.drawPath(path)

    def rect(x, y, w, h, radius=2):
        p.drawRoundedRect(QRectF(x, y, w, h), radius, radius)

    if name == "equity":
        line(3, 3, 3, 20, 21, 20)
        line(6, 14, 11, 9, 14, 12, 21, 5)
        line(16, 5, 21, 5, 21, 10)
    elif name == "positions":
        for x, y, h in ((6, 8, 9), (12, 5, 7), (18, 10, 8)):
            line(x, y-3, x, y)
            rect(x-2, y, 4, h, .6)
            line(x, y+h, x, y+h+3)
    elif name == "pulse":
        line(2, 12, 6, 12, 9, 4, 14, 20, 17, 12, 22, 12)
    elif name == "trades":
        line(3, 8, 20, 8, 16, 4)
        line(21, 16, 4, 16, 8, 20)
    elif name == "orders":
        rect(4, 3, 16, 18)
        line(8, 8, 16, 8)
        line(8, 12, 16, 12)
        line(8, 16, 12, 16)
    elif name == "log":
        rect(2, 4, 20, 16)
        line(6, 9, 9, 12, 6, 15)
        line(12, 15, 17, 15)
    elif name == "guard":
        path = QPainterPath(QPointF(12, 2))
        path.lineTo(21, 6)
        path.cubicTo(21, 15, 18, 19, 12, 22)
        path.cubicTo(6, 19, 3, 15, 3, 6)
        path.closeSubpath()
        p.drawPath(path)
        line(8, 12, 11, 15, 16, 9)
    elif name == "settings":
        for y, x in ((6, 9), (12, 16), (18, 8)):
            line(3, y, x-2.3, y)
            line(x+2.3, y, 21, y)
            p.drawEllipse(QPointF(x, y), 2.2, 2.2)
    elif name == "search":
        p.drawEllipse(QPointF(10.5, 10.5), 7, 7)
        line(15.6, 15.6, 21, 21)
    elif name == "verified":
        p.drawEllipse(QPointF(12, 12), 9.5, 9.5)
        line(7, 12, 10.5, 15.5, 17, 8.5)
    elif name == "focus":
        for _ in range(4):
            line(3, 9, 3, 4, 8, 4)
            p.translate(12, 12)
            p.rotate(90)
            p.translate(-12, -12)
    elif name == "waves":
        for y in (7, 12, 17):
            path = QPainterPath(QPointF(2, y))
            path.cubicTo(10, y-7, 12, y+7, 22, y-1)
            p.drawPath(path)
    elif name == "star":
        line(12, 2, 15.1, 8.5, 22, 9.4, 17, 14.3, 18.2, 21.4,
             12, 18, 5.8, 21.4, 7, 14.3, 2, 9.4, 8.9, 8.5, 12, 2)
    elif name == "panel":
        rect(2.5, 4, 19, 16)
        line(14, 5, 14, 19)
    elif name == "sun":
        p.drawEllipse(QPointF(12, 12), 4, 4)
        p.translate(12, 12)
        for _ in range(8):
            line(0, 7, 0, 10)
            p.rotate(45)
    elif name == "moon":
        path = QPainterPath(QPointF(10, 3))
        path.cubicTo(0, 4, 0, 22, 13, 21)
        path.quadTo(19, 20, 21, 14)
        path.cubicTo(14, 17, 7, 10, 10, 3)
        p.drawPath(path)


def icon(name, color):
    pix = QPixmap(72, 72)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.scale(3, 3)
    draw_symbol(painter, name, color)
    painter.end()
    pix.setDevicePixelRatio(3)
    return QIcon(pix)


class NavButton(QPushButton):
    def __init__(self, tabs, index, symbol):
        super().__init__(tabs.tabText(index))
        self.index = index
        self.symbol = symbol
        self.setObjectName("navItem")
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setFixedHeight(43)
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(lambda: tabs.setCurrentIndex(index))
        self.setToolTip(self.caption())

    def caption(self):
        # Qt escapes button mnemonics. Our custom QPainter draws literal text.
        return self.text().replace("&&", "&")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        selected = self.isChecked()
        color = CURRENT["INK" if selected else "TEXT" if self.underMouse() else "MUTED"]
        if selected or self.underMouse():
            p.setBrush(QColor(CURRENT["SEL_BG" if selected else "FIELD"]))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(rect, 7, 7)
        if self.hasFocus() and not selected:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(CURRENT["MUTED"]), 1))
            p.drawRoundedRect(rect, 7, 7)
        compact = self.width() < 70
        p.save()
        p.translate((rect.width()-18)/2 + 1 if compact else 13, (self.height()-18)/2)
        p.scale(.75, .75)
        draw_symbol(p, self.symbol, color)
        p.restore()
        if not compact:
            p.setPen(QColor(color))
            font = p.font()
            font.setBold(selected)
            p.setFont(font)
            p.drawText(rect.adjusted(42, 0, -2, 0), Qt.AlignVCenter | Qt.AlignLeft, self.caption())
        p.end()


class Navigation(QFrame):
    def __init__(self, tabs, symbols=None, sections=None):
        super().__init__()
        self.setObjectName("navigation")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 16, 10, 14)
        layout.setSpacing(4)
        self.items = [NavButton(tabs, i, glyph) for i, glyph in enumerate(symbols or
            ("equity", "pulse", "trades", "orders", "log", "guard", "settings"))]
        self.headings = []
        for title, indices in sections or (("交易", range(4)), ("管理", range(4, len(self.items)))):
            if self.headings:
                layout.addSpacing(12)
                layout.addWidget(hline())
                layout.addSpacing(12)
            heading = label(title, "groupTitle")
            self.headings.append(heading)
            layout.addWidget(heading)
            for idx in indices:
                layout.addWidget(self.items[idx])
        layout.addStretch()
        tabs.currentChanged.connect(self.sync)
        self.sync(tabs.currentIndex())

    def paintEvent(self, event):
        super().paintEvent(event)
        if not is_starlight() or self.width() < 100:
            return
        height = min(230, self.height()-self.items[-1].geometry().bottom()-14)
        if height > 96:
            with QPainter(self) as painter:
                coast(painter, QRectF(0, self.height()-height, self.width()-1, height),
                      CURRENT["SIDE"], left=0, fade=.55, shore=True)

    def sync(self, index):
        if 0 <= index < len(self.items):
            self.items[index].setChecked(True)
            if any(item.hasFocus() for item in self.items):
                self.items[index].setFocus(Qt.OtherFocusReason)

    def adapt(self, width):
        compact = width < 1260
        self.setFixedWidth(66 if compact else 164)
        for heading in self.headings:
            heading.setVisible(not compact)
        for item in self.items:
            item.setToolTip(item.caption())
