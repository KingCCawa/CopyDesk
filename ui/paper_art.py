"""Paint the preview and PNG from the same anonymous paper metrics."""
from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen

import theme_qss

# Static QR for https://github.com/KingCCawa/CopyDesk (no user-provided payload).
_REPO = """11111110011001001011101111111
10000010010111011100001000001
10111010101110100001101011101
10111010111000011001001011101
10111010110011001011101011101
10000010111001111110101000001
11111110101010101010101111111
00000000101111011000000000000
10111110001010110001001111100
01000000000010001011101110001
01110111010010010110100010000
01001101101100111001000001010
00001011011000010101000001100
11010001000111111010111110001
01010011010011111010110011100
01111101101111010001111110010
01000111101110101101010101100
10000000001000001001011110101
10111111011000010100101110100
10111000010110110000111000010
10101110010110011101111110111
00000000101111101010100011111
11111110000001111011101011100
10000010100101001001100010000
10111010100000100110111110100
10111010111111001111100001111
10111010100111111101111111110
10000010001001000000110101010
11111110100111110001001110100""".splitlines()


def _qr(p, x, y):
    p.setRenderHint(QPainter.Antialiasing, False)
    p.fillRect(x, y, 148, 148, QColor("white"))
    for j, row in enumerate(_REPO, 4):
        for i, bit in enumerate(row, 4):
            if bit == "1":
                p.fillRect(x + i*4, y + j*4, 4, 4, QColor("#101215"))


def _text(p, x, baseline, text, color, size, bold=False, width=1000):
    font = QFont(p.font())
    font.setPixelSize(size)
    font.setBold(bold)
    p.setFont(font)
    p.setPen(QColor(color))
    text = p.fontMetrics().elidedText(text, Qt.ElideRight, width)
    p.drawText(QPointF(x, baseline), text)


def _lines(p, rows, colors, rect, grid, muted):
    lo = min(v for m in rows for _, v in m.points)
    hi = max(v for m in rows for _, v in m.points)
    if hi == lo:
        hi, lo = .01, -.01
    start, end = rows[0].points[0][0], rows[0].points[-1][0]
    for i in range(5):
        y = rect.top() + rect.height()*i/4
        p.setPen(QPen(QColor(grid), 1))
        p.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
        _text(p, rect.right()+12, y+6, f"{hi-(hi-lo)*i/4:.2%}", muted, 17)
    for m, color in zip(rows, colors):
        if not m.exits:
            continue
        path = QPainterPath()
        for idx, (stamp, value) in enumerate(m.points):
            x = rect.left() + (stamp-start)/(end-start)*rect.width()
            y = rect.bottom() - (value-lo)/(hi-lo)*rect.height()
            if idx:
                path.lineTo(x, path.currentPosition().y())
                path.lineTo(x, y)
            else:
                path.moveTo(x, y)
        if len(rows) == 1:
            area = QPainterPath(path)
            area.lineTo(rect.bottomRight())
            area.lineTo(rect.bottomLeft())
            grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            tint = QColor(color)
            tint.setAlpha(65)
            grad.setColorAt(0, tint)
            tint.setAlpha(5)
            grad.setColorAt(1, tint)
            p.fillPath(area, grad)
        p.setPen(QPen(QColor(color), 3.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        p.setBrush(QColor(color))
        p.drawEllipse(path.currentPosition(), 4, 4)


def interval(m):
    return "   —   ".join(datetime.fromtimestamp(x).strftime("%Y-%m-%d %H:%M:%S")
                          for x in (m.points[0][0], m.points[-1][0]))


def pct(value):
    return "—" if value is None else f"{value:.2%}"


def render(rows, names, en, *, poster=False, incomplete=False):
    """No identity, amount, or instrument is drawn in poster mode."""
    palette = theme_qss.DARK if poster else theme_qss.CURRENT
    image = QImage(1080, 620 if poster else 465, QImage.Format_RGB32)
    image.fill(QColor(palette["PANEL"]))
    p = QPainter(image)
    try:
        p.setRenderHint(QPainter.Antialiasing)
        text, muted, grid = (palette[k] for k in ("TEXT", "MUTED", "BORDER"))
        colors = [palette["INK"], palette["GOOD"], "#82ABFF" if palette["BG"] == "#111215" else "#3464CC"]
        m = rows[0]
        if poster:
            gold = colors[0]
            path = QPainterPath()
            for offset in (0, 10):
                path.moveTo(48, 62+offset)
                path.lineTo(64, 48+offset)
                path.lineTo(75, 54+offset)
                path.lineTo(92, 34+offset)
            p.setPen(QPen(QColor(gold), 4))
            p.drawPath(path)
            _text(p, 110, 67, "CopyDesk", text, 32, True)
            _text(p, 48, 122, "PAPER COPY   /   REALIZED RETURN" if en else "模拟跟单   /   已实现收益率", muted, 21)
            _text(p, 44, 212, f"{m.gain:+.2%}", gold, 80, True, 510)
            _text(p, 48, 254, interval(m), muted, 19)
            for i, (caption, value) in enumerate((
                ("Drawdown" if en else "最大回撤", pct(m.drawdown)),
                ("Win rate" if en else "平仓胜率", pct(m.win_rate)),
                ("Exits" if en else "平仓笔数", str(m.exits)),
            )):
                _text(p, 570+i*164, 151, caption, muted, 20)
                _text(p, 570+i*164, 202, value, text, 30, True, 151)
            _lines(p, rows, colors, QRectF(48, 303, 725, 159), grid, muted)
            _text(p, 48, 519, "Simulation only  ·  Zero slippage" if en else "模拟结果不代表实盘表现   ·   零滑点", text, 22, True)
            _text(p, 48, 555, "Excludes fees, funding and unrealized P&L." if en else "未计手续费、资金费及浮盈亏。", muted, 19)
            if incomplete:
                _text(p, 48, 591, "Records may be incomplete." if en else "记录可能有缺口。", gold, 19)
            _text(p, 894, 414, "GitHub  ↗", text, 22, True)
            _qr(p, 886, 438)
        else:
            for i, (name, row) in enumerate(zip(names, rows)):
                x = 34+i*350
                _text(p, x, 44, name, text, 23, True, 305)
                _text(p, x, 83, f"{row.gain:+.2%}" if row.exits else "—", colors[i], 30, True, 310)
                caption = "Drawdown" if en else "最大回撤"
                count = ("exit" if row.exits == 1 else "exits") if en else "笔平仓"
                _text(p, x, 115, f"{caption} {pct(row.drawdown if row.exits else None)}  ·  {row.exits} {count}", muted, 17, width=334)
            _lines(p, rows, colors, QRectF(34, 156, 925, 234), grid, muted)
            _text(p, 34, 440, interval(m), muted, 19)
    finally:
        p.end()
    return image
