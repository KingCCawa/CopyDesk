"""Local preview and explicit PNG export for identity-free session reports."""
from pathlib import Path

from PySide6.QtCore import QIODevice, QRectF, QSaveFile, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QDialog, QFileDialog, QHBoxLayout, QLabel,
                               QMessageBox, QPushButton, QVBoxLayout)

from ui.poster_common import _qr, _text, interval_text
from ui.star_art import SKINS, sky
from ui.star_studio import CardOptions, studio_for


def render_live(report, en=False, *, example=False, skin="classic", stars=True, dates_only=False):
    return _render(report, en, example, None, skin, stars, dates_only)


def render_okx(report, mode, en=False, *, skin="classic", stars=True, dates_only=False):
    if mode not in ("demo", "live"):
        raise ValueError("Unknown OKX environment")
    return _render(report, en, False, mode, skin, stars, dates_only)


def _amount(value, signed=False):
    if value and (abs(value) * 10000 < 1 or abs(value) >= 1000000):
        return format(value, "+.3E" if signed else ".3E")
    return format(value, "+.4f" if signed else ".4f").rstrip("0").rstrip(".")


def _render(report, en, example, mode, skin, stars, dates_only):
    points = report.points
    start, end = points[0][0], points[-1][0]
    gain = points[-1][1]
    text, muted, gold = "#f5f4ef", "#aeb6c3", "#f1cb8d"
    accent = "#70dfb9" if gain >= 0 else "#ff918b"
    palette = SKINS.get(skin)
    if palette:
        text, muted, gold = (palette[k] for k in ("TEXT", "MUTED", "INK"))
        accent = palette["GOOD" if gain >= 0 else "BAD"]
    image = QImage(1200, 720, QImage.Format_RGB32)
    image.fill(QColor("#111419"))
    with QPainter(image) as p:
        p.setRenderHint(QPainter.Antialiasing)
        bg = QLinearGradient(0, 0, 1150, 680)
        bg.setColorAt(0, QColor("#21242b"))
        bg.setColorAt(.62, QColor("#121519"))
        bg.setColorAt(1, QColor("#191e25"))
        p.fillRect(image.rect(), bg)
        if palette:
            sky(p, QRectF(image.rect()), skin, stars)

        def label(x, y, string, size=22, color=text, bold=False, width=1000):
            _text(p, x, y, string, color, size, bold, width)

        logo = QPainterPath()
        for dy in (0, 11):
            logo.moveTo(54, 65+dy)
            logo.lineTo(72, 49+dy)
            logo.lineTo(86, 56+dy)
            logo.lineTo(106, 35+dy)
        p.setPen(QPen(QColor(gold), 5))
        p.drawPath(logo)
        label(124, 73, "CopyDesk", 38, bold=True)
        if mode:
            brand = ("OKX   /   LIVE COPY" if en else "OKX   /   实盘跟单") if mode == "live" else (
                "OKX   /   DEMO COPY" if en else "OKX   /   模拟环境")
        else:
            brand = "BINANCE   /   LIVE COPY" if en else "币安   /   实盘跟单"
        label(355, 70, brand, 23, gold, True)
        if example:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(palette["PANEL"] if palette else "#473c2c"))
            p.drawRoundedRect(QRectF(938, 31, 210, 55), 13, 13)
            label(958 if en else 992, 67, "SAMPLE DATA" if en else "示例数据", 24, gold, True)
        p.fillRect(54, 110, 1092, 1, QColor(palette["BORDER"] if palette else "#3b3e44"))
        if mode:
            title = ("P&L change" if en else "区间盈亏变化") + " · " + report.currency
            amount = _amount(gain, True)
            stats = ((658, "最大回落", "Largest decline", _amount(report.decline)),
                     (925, "采样次数", "Samples", str(len(points))))
        else:
            title = "Equity change" if en else "区间净值变化"
            amount = f"{gain:+.2%}"
            stats = ((658, "最大回撤", "Max drawdown", f"{report.drawdown:.2%}"),
                     (925, "区间最高涨幅", "Peak gain", f"{report.peak:+.2%}"))
        label(54, 166, title, 25, muted)
        label(48, 264, amount, min(95, 900 // len(amount)), accent, True, 581)
        for x, cn, eng, value in stats:
            label(x, 182, eng if en else cn, 22, muted)
            label(x, 252, value, min(41, 335 // len(value)), text, True, 222)

        lo = min(v for _, v in points)
        hi = max(v for _, v in points)
        if lo == hi:
            lo, hi = (-1, 1) if mode else (-.01, .01)
        for i in range(4):
            level = hi - (hi-lo)*i/3
            y = 324 + 67*i
            p.fillRect(55, y, 875, 1, QColor(palette["BORDER"] if palette else "#33373d"))
            label(944, y+7, _amount(level) if mode else f"{level:.2%}", 18, muted, width=193)
        path = QPainterPath()
        for idx, (ts, value) in enumerate(points):
            x = 55 + (ts-start)/(end-start)*875
            y = 324 + float((hi-value)/(hi-lo))*201
            (path.lineTo if idx else path.moveTo)(x, y)
        area = QPainterPath(path)
        area.lineTo(930, 552)
        area.lineTo(55, 552)
        shade = QLinearGradient(0, 320, 0, 552)
        tint = QColor(accent)
        tint.setAlpha(82)
        shade.setColorAt(0, tint)
        tint.setAlpha(0)
        shade.setColorAt(1, tint)
        p.fillPath(area, shade)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(accent), 4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(accent))
        p.drawEllipse(path.currentPosition(), 7, 7)
        interval = interval_text(start, end, dates_only=dates_only, seconds=bool(mode))
        label(54, 596, interval, 22, text, True)
        if mode:
            note = ("One trader · Change in cumulative copy P&L since first sample." if en else
                    "单一带单员 · 以首个采样点为基准，显示累计跟单盈亏的变化。")
        else:
            note = "Includes open P&L and account transfers." if en else "净值含浮动盈亏，出入金也会影响曲线。"
        label(54, 642, note, 20, muted)
        label(54, 682, "github.com/KingCCawa/CopyDesk", 19, gold)
        _qr(p, 998, 550)
    return image


def show_live_poster(parent, report, en):
    dialog = QDialog(parent)
    title = "Live copy · Share equity chart" if en else "实盘跟单 · 分享净值曲线"
    dialog.setWindowTitle(title)
    layout = QVBoxLayout(dialog)
    if report is None:
        layout.addWidget(QLabel("Two verified live copy samples are needed in this period."
                                if en else "所选区间需要至少两个已确认的实盘跟单快照。"))
        close = QPushButton("Close" if en else "关闭")
        close.clicked.connect(dialog.reject)
        layout.addWidget(close)
        dialog.exec()
        return
    message = ("Current live session only. Dates and percentages are visible."
               if en else "仅本次实盘跟单。图片保留时间与百分比，分享前请核对。")
    _preview(dialog, lambda **style: render_live(report, en, **style), en, message, "CopyDesk-Live.png")


def show_okx_poster(parent, report, mode, en):
    dialog = QDialog(parent)
    dialog.setWindowTitle("OKX · Share copy P&L" if en else "OKX · 分享跟单盈亏")
    QVBoxLayout(dialog)
    message = ("The image shows amounts, currency, environment and period. Check before sharing."
               if en else "图片含盈亏变化金额、币种、环境和区间，不含昵称和账户标识。分享前请核对。")
    _preview(dialog, lambda **style: render_okx(report, mode, en, **style),
             en, message, f"CopyDesk-OKX-{mode}.png")


def _preview(dialog, render, en, caption, filename):
    parent, layout, title = dialog.parentWidget(), dialog.layout(), dialog.windowTitle()
    preview = QLabel()
    studio = studio_for(parent)
    screen = parent.screen().availableGeometry()
    width = min(840, max(360, int((screen.height() - (224 if studio else 172)) / .6)),
                int(screen.width() * .85))
    image = None
    message = QLabel(caption)

    def refresh():
        nonlocal image
        image = render(**studio.card_settings()) if studio else render()
        preview.setPixmap(QPixmap.fromImage(image).scaledToWidth(width, Qt.SmoothTransformation))
        message.setText(caption)

    if studio:
        layout.addWidget(CardOptions(studio, en, refresh))
    refresh()
    layout.addWidget(preview)
    message.setWordWrap(True)
    layout.addWidget(message)
    row = QHBoxLayout()
    layout.addLayout(row)
    row.addStretch()
    copy = QPushButton("Copy image" if en else "复制图片")
    save = QPushButton("Save PNG" if en else "保存 PNG")
    save.setProperty("role", "accent")
    row.addWidget(copy)
    row.addWidget(save)

    def copy_image():
        QApplication.clipboard().setImage(image)
        message.setText("Image copied" if en else "图片已复制")

    def save_image():
        path, _ = QFileDialog.getSaveFileName(dialog, save.text(), filename, "PNG (*.png)")
        if not path:
            return
        if not path.lower().endswith(".png"):
            path += ".png"
            if Path(path).exists() and QMessageBox.question(
                    dialog, title, "Replace file?" if en else "替换现有文件？") != QMessageBox.Yes:
                return
        output = QSaveFile(path)
        if output.open(QIODevice.WriteOnly) and image.save(output, "PNG") and output.commit():
            message.setText("Image saved" if en else "图片已保存")
        else:
            QMessageBox.warning(dialog, title, "Could not save PNG." if en else "图片保存失败。")

    copy.clicked.connect(copy_image)
    save.clicked.connect(save_image)
    dialog.exec()
