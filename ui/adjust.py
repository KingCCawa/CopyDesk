"""Draft-only sizing controls. No account access or configuration writes."""
import re

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QDialog, QFrame, QGraphicsDropShadowEffect, QHBoxLayout,
    QLineEdit, QPushButton, QSizePolicy, QSlider, QStyle, QStyleOptionButton,
    QStylePainter, QVBoxLayout)

import i18n
from core.sizing import COPY_MULTIPLIERS, parse_multiplier
from theme_qss import CURRENT
from ui.navigation import icon
from ui.widgets import card, label, repolish


class SizeButton(QPushButton):
    textChanged = Signal(str)

    def __init__(self, value, kind):
        super().__init__(str(value))
        self.kind = kind
        self.setObjectName("sizeControl")
        self.setProperty("keepNativeLanguage", True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumHeight(38)
        self.setAutoDefault(False)

    def paintEvent(self, event):
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        opt.text += "×"
        painter = QStylePainter(self)
        painter.drawControl(QStyle.CE_PushButton, opt)
        color = CURRENT["MUTED" if self.isEnabled() else "DIM_FG"]
        icon("settings", color).paint(painter, self.width()-27, (self.height()-16)//2, 16, 16)
        painter.end()

    def setText(self, value):
        if self.text() != value:
            super().setText(value)
            self.textChanged.emit(value)

    def edit(self, multiple, leverage):
        dialog = Adjustment(self.window(), self.kind, multiple, leverage)
        if dialog.exec() and self.isEnabled():
            self.setText(dialog.value())
        dialog.deleteLater()


class MultiplierButton(SizeButton):
    def __init__(self, multiple):
        super().__init__(multiple, "copy")

    def count(self):
        return len(COPY_MULTIPLIERS)

    def setCurrentIndex(self, index):
        self.setText(str(COPY_MULTIPLIERS[index]))

    def currentData(self):
        return parse_multiplier(self.text())


class Track(QSlider):
    """A click anywhere on the track moves the thumb directly to that value."""
    def _seek(self, event):
        x = round(event.position().x()) - 9
        self.setValue(QStyle.sliderValueFromPosition(
            self.minimum(), self.maximum(), x, max(1, self.width()-18)))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.setSliderDown(True)
            self._seek(event)
        else:
            event.ignore()

    def mouseMoveEvent(self, event):
        if self.isSliderDown():
            self._seek(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.setSliderDown(False)

    def wheelEvent(self, event):
        event.ignore()


class Adjustment(QDialog):
    def __init__(self, parent, kind, multiple, leverage):
        super().__init__(parent, Qt.Dialog | Qt.FramelessWindowHint)
        t = i18n.translate
        self.kind, self.multiple, self.leverage = kind, multiple, leverage
        lev = kind == "leverage"
        self.scale = 1 if lev else 10
        title = t({"copy": "调整跟单倍数", "leverage": "调整下单杠杆", "okx": "调整每单倍数"}[kind])
        self.setWindowTitle(title)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedWidth(464)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 22)
        box, body = card(22)
        box.setObjectName("adjustment")
        shadow = QGraphicsDropShadowEffect(box)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 5)
        shadow.setColor(QColor(0, 0, 0, 85))
        box.setGraphicsEffect(shadow)
        outer.addWidget(box)
        body.setSpacing(12)

        def button(text, slot):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(slot)
            return b

        header = QHBoxLayout()
        header.addWidget(label(title, "h2"))
        header.addStretch()
        header.addWidget(label("1–125×" if lev else "0.1–10×", "caption"))
        body.addLayout(header)
        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.minus = button("−", lambda: self.slider.setValue(self.slider.value()-1))
        self.plus = button("+", lambda: self.slider.setValue(self.slider.value()+1))
        self.field = QLineEdit()
        self.field.setObjectName("factorInput")
        self.field.setAccessibleName(title)
        self.field.setAlignment(Qt.AlignCenter)
        self.field.setMinimumHeight(46)
        suffix = QHBoxLayout(self.field)
        suffix.setContentsMargins(0, 0, 14, 0)
        suffix.addStretch()
        unit = label("×", "h2")
        unit.setAttribute(Qt.WA_TransparentForMouseEvents)
        suffix.addWidget(unit)
        self.field.setTextMargins(28, 0, 28, 0)
        for b, name in ((self.minus, "减少"), (self.plus, "增加")):
            b.setAccessibleName(t(name))
            b.setObjectName("factorStep")
            b.setFixedSize(46, 46)
            b.setAutoRepeat(True)
        controls.addWidget(self.minus)
        controls.addWidget(self.field, 1)
        controls.addWidget(self.plus)
        body.addLayout(controls)

        self.slider = Track(Qt.Horizontal)
        self.slider.setObjectName("factorTrack")
        self.slider.setAccessibleName(title)
        self.slider.setRange(1, 125 if lev else 100)
        self.slider.setFixedHeight(26)
        self.slider.setCursor(Qt.PointingHandCursor)
        self.slider.valueChanged.connect(lambda n: self.field.setText(f"{n/self.scale:g}"))
        body.addWidget(self.slider)
        presets = QHBoxLayout()
        presets.setSpacing(6)
        self.presets = {}
        for n in ((1, 5, 10, 20, 50, 125) if lev else (.1, .5, 1, 2, 5, 10)):
            b = button(f"{n}×", lambda _, v=n: self.field.setText(str(v)))
            b.setObjectName("factorPreset")
            b.setCheckable(True)
            b.setAutoExclusive(True)
            presets.addWidget(b, 1)
            self.presets[n] = b
        body.addLayout(presets)

        self.info = label("", "caption")
        self.info.setWordWrap(True)
        self.info.setMinimumHeight(36)
        body.addWidget(self.info)
        preview, metrics = card(14)
        preview.setObjectName("sizeExample")
        metrics.setSpacing(7)
        self.example = label("", "caption")
        metrics.addWidget(self.example)
        self.values = []
        for name in (["目标订单金额"] if kind == "okx" else ["目标名义仓位", "预计保证金"]):
            row = QHBoxLayout()
            row.addWidget(label(t(name), "caption"))
            value = label("", "section")
            row.addWidget(value, 1, Qt.AlignRight)
            metrics.addLayout(row)
            self.values.append(value)
        body.addWidget(preview)
        note = label(t("实际倍数以 OKX 允许范围为准。" if kind == "okx" else
                       "新开仓超限时按交易对档位降低杠杆。保证金不足会缩量或跳过，无法核实则跳过。"), "help")
        note.setWordWrap(True)
        body.addWidget(note)
        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.cancel = button(t("取消"), self.reject)
        self.confirm = button(t("应用"), self.accept)
        self.confirm.setProperty("role", "accent")
        self.confirm.setDefault(True)
        actions.addWidget(self.cancel, 1)
        actions.addWidget(self.confirm, 2)
        body.addLayout(actions)
        self.field.textChanged.connect(self.refresh)
        self._value = ""
        self.field.setText(str(leverage if lev else multiple))
        self.field.setFocus()
        self.field.selectAll()

    def exec(self):
        shade = QFrame(self.parentWidget())
        shade.setObjectName("dialogShade")
        shade.setGeometry(self.parentWidget().rect())
        shade.show()
        shade.raise_()
        try:
            return super().exec()
        finally:
            shade.hide()
            shade.deleteLater()

    def accept(self):
        if self._value:
            super().accept()

    def value(self):
        return self._value

    def refresh(self, text):
        t = i18n.translate
        raw = text.strip()
        lev = self.kind == "leverage"
        self._value = ""
        if lev:
            if re.fullmatch(r"[1-9][0-9]{0,2}", raw) and int(raw) <= 125:
                self._value = raw
        elif self.kind == "okx":
            if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", raw) and .1 <= float(raw) <= 10:
                self._value = raw
        else:
            try:
                self._value = str(parse_multiplier(raw))
            except ValueError:
                pass
        valid = bool(self._value)
        self.confirm.setEnabled(valid)
        self.info.setProperty("state", "" if valid else "danger")
        repolish(self.info)
        value = float(self._value) if valid else 0
        for n, b in self.presets.items():
            b.setAutoExclusive(False)
            b.setChecked(n == value)
            b.setAutoExclusive(True)
        if valid:
            with QSignalBlocker(self.slider):
                self.slider.setValue(round(value*self.scale))
        self.minus.setEnabled(self.slider.value() > 1)
        self.plus.setEnabled(self.slider.value() < self.slider.maximum())
        guidance = {
            "copy": "1× 按你与带单员的资金比例跟单。调到 2×，目标数量翻倍，下单杠杆不变。",
            "leverage": "跟单倍数决定目标仓位。\n调高下单杠杆只会减少所需初始保证金。",
            "okx": "按订单价值计算，0.5 表示一半。范围 0.1–10×，受 OKX 限制，杠杆由交易所管理。",
        }
        errors = {
            "copy": "跟单倍数须为 0.1–10×，步长 0.1×。",
            "leverage": "下单杠杆必须为 1 到 125 的整数",
            "okx": "请输入 0.1 到 10 之间的倍数。",
        }
        self.info.setText(t((guidance if valid else errors)[self.kind]))
        self.field.setAccessibleDescription(self.info.text())
        if self.kind == "okx":
            self.example.setText(t("示例 · 带单员订单 1,000 USDT"))
        else:
            fixed = f"{t('跟单倍数')} {self.multiple}×" if lev else f"{t('下单杠杆')} {self.leverage}×"
            self.example.setText(t("示例 · 等比仓位 1,000 USDT") + "  ·  " + fixed)
        target = 1000 * (self.multiple if lev else value)
        self.values[0].setText(f"{target:,.2f} USDT" if valid or lev else "—")
        if self.kind != "okx":
            margin = target / (value if lev else self.leverage) if valid else 0
            self.values[1].setText(f"{margin:,.2f} USDT" if valid else "—")
            high = valid and (value if lev else self.leverage) >= 50
            self.values[1].setProperty("state", "danger" if high else "")
            self.values[1].setToolTip(t("高杠杆下，逐仓初始保证金缓冲更小。") if high else "")
            repolish(self.values[1])
