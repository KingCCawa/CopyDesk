"""Local, deterministic artwork for the Star studio and optional share skins."""
from math import cos, sin, pi
from random import Random

from ui.seascape import coast

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QIcon, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPixmap, QRadialGradient)

# Exports keep their own contrast against the fixed illustrated backgrounds.
NIGHT_CARD = {
    "BG": "#090F20", "PANEL": "#121E37", "BORDER": "#293C5D", "TEXT": "#EEF4FF",
    "INK": "#ACCEFF", "MUTED": "#B6C6E2", "GOOD": "#65E3BE", "BAD": "#FF90AC",
}
AURORA = {
    **NIGHT_CARD, "PANEL": "#09252F", "BORDER": "#28515B", "TEXT": "#E8FFF9",
    "INK": "#91F0D1", "MUTED": "#AAD4D3", "GOOD": "#76F0BD", "BAD": "#FF9C9D",
}
SKINS = {"starlight": NIGHT_CARD, "aurora": AURORA}


def sparkle(p, x, y, radius, color):
    star = QPainterPath(QPointF(x, y-radius))
    for i in range(1, 9):
        a = pi*i/4
        r = radius * (.32 if i % 2 else 1)
        star.lineTo(x+sin(a)*r, y-cos(a)*r)
    p.fillPath(star, QColor(color))


def night_icon():
    pix = QPixmap(256, 256)
    pix.fill(Qt.transparent)
    with QPainter(pix) as p:
        p.setRenderHint(QPainter.Antialiasing)
        bg = QLinearGradient(0, 0, 230, 230)
        bg.setColorAt(0, QColor("#16425B"))
        bg.setColorAt(1, QColor("#081929"))
        p.setPen(QPen(QColor("#33617C"), 5))
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(3, 3, 250, 250), 51, 51)
        for offset, color in ((0, "#F2F7FF"), (35, "#74D1E9")):
            path = QPainterPath(QPointF(33, 163+offset))
            path.lineTo(98, 106+offset)
            path.lineTo(149, 131+offset)
            path.lineTo(223, 54+offset)
            p.setPen(QPen(QColor(color), 18, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(path)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#FFD291"))
        p.drawEllipse(QPointF(124, 62), 16, 16)
    return QIcon(pix)


def sky(p, rect, skin, stars=True):
    """Paint a subdued sky behind the chart. Keep the bright detail at the top."""
    p.save()
    p.setClipRect(rect, Qt.IntersectClip)
    p.translate(rect.topLeft())
    w, h = rect.width(), rect.height()
    base = QRectF(0, 0, w, h)
    if skin == "starlight":
        base_color = "#0B1B2C"
        p.fillRect(base, QColor(base_color))
        if stars:
            if h < 180:
                coast(p, QRectF(w*.25, 0, w*.75, h), base_color, left=.34, fade=0)
            else:
                coast(p, QRectF(w*.42, 0, w*.47, 135), base_color, left=.36, right=.28, fade=.32)
        p.restore()
        return
    bg = QLinearGradient(0, 0, w, h*.78)
    for stop, color in zip((0, .56, 1), ("#0C3642", "#071F28", "#0C3038")):
        bg.setColorAt(stop, QColor(color))
    p.fillRect(base, bg)
    for x, y, radius, rgb in ((.88, -.05, .46, "#12CBB1"), (.55, .04, .31, "#60A9CA")):
        glow = QRadialGradient(x*w, y*h, radius*w)
        c = QColor(rgb)
        c.setAlpha(83)
        glow.setColorAt(0, c)
        c.setAlpha(0)
        glow.setColorAt(1, c)
        p.fillRect(base, glow)
    if stars:
        rng = Random(42)
        p.setPen(Qt.NoPen)
        for _ in range(int(w/8)):
            x, y = rng.uniform(.49, 1)*w, rng.random()**1.6 * min(.88*h, w*.15)
            r = rng.uniform(.4, 1.45)
            p.setBrush(QColor(211, 237, 255, rng.randrange(38, 145)))
            p.drawEllipse(QPointF(x, y), r, r)
        points = [QPointF(x*w, y*min(h, w*.17)) for x, y in
                  ((.56,.28), (.61,.41), (.66,.18), (.724,.33), (.765,.12))]
        p.setPen(QPen(QColor(190, 223, 255, 62), 1.1))
        p.drawPolyline(points)
        for i, point in enumerate(points):
            sparkle(p, point.x(), point.y(), (3, 5, 8, 4, 6)[i], "#FFE1AE" if i == 2 else "#C8EBFF")
    p.restore()
