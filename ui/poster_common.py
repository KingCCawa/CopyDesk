"""Shared CopyDesk branding and text for local image exports."""
from datetime import datetime
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QPainter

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


def interval_text(start, end, *, dates_only=False, seconds=True):
    pattern = "%Y-%m-%d" if dates_only else "%Y-%m-%d %H:%M:%S" if seconds else "%Y-%m-%d %H:%M"
    first, last = (datetime.fromtimestamp(stamp).strftime(pattern) for stamp in (start, end))
    return first if dates_only and first == last else f"{first}   —   {last}"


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
