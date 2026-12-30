"""Frozen local paper snapshots for analysis, comparison and opt-in PNG sharing."""
from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout,
                               QHBoxLayout, QMessageBox, QPushButton, QVBoxLayout, QWidget)

import i18n
from simulation.insights import Sample, compare
from ui.paper_art import interval, pct, render
from ui.star_studio import CardOptions, studio_for
from ui.segments import Segments
from ui.widgets import label


class Preview(QWidget):
    image = None

    def paintEvent(self, event):
        if self.image is None:
            return
        size = self.image.size().scaled(self.size(), Qt.KeepAspectRatio)
        rect = self.rect()
        rect.setSize(size)
        rect.moveCenter(self.rect().center())
        with QPainter(self) as p:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(rect, self.image)


class PaperInsights(QDialog):
    def __init__(self, page, index):
        super().__init__(page)
        self.en = i18n.get_language() == "en"
        t = self.tr_text
        self.setWindowTitle(t("模拟跟单 · 分析与分享", "Paper copy · Analyze and share"))
        self.resize(900, 600)
        self.setMinimumSize(760, 490)
        self.samples = [Sample.capture(s, r, s.pid in page.errors)
                        for s, r in zip(page.trials, page.results)]
        self.main = self.samples[index]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(14)
        top = QHBoxLayout()
        self.tabs = Segments([(t("交易员体检", "Trader profile"), 0),
                              (t("收益对比", "Compare"), 1), (t("分享海报", "Poster"), 2)])
        top.addWidget(self.tabs)
        top.addStretch()
        self.period = Segments([(f"{n}D" if self.en else f"{n} 天", n) for n in (7, 30, 90)]
                               + [(t("全部", "All"), 0)], selected=3, compact=True)
        top.addWidget(self.period)
        layout.addLayout(top)
        self.title = label()
        self.title.setTextFormat(Qt.PlainText)
        self.title.setProperty("keepNativeLanguage", True)
        layout.addWidget(self.title)
        self.pickers = QWidget()
        choices = QHBoxLayout(self.pickers)
        choices.setContentsMargins(0, 0, 0, 0)
        choices.addWidget(label(t("同时对比", "Compare with"), "caption"))
        self.boxes = []
        for slot in range(2):
            box = QComboBox()
            box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            box.setAccessibleName(t("对比交易员", "Compare trader") + f" {slot+1}")
            box.addItem(t("未选择", "None"), -1)
            for j, sample in enumerate(self.samples):
                if j != index and sample.end and sample.trades:
                    box.addItem(f"{j+1}  ·  {sample.name}", j)
            if slot+1 < box.count():
                box.setCurrentIndex(slot+1)
            self.boxes.append(box)
            choices.addWidget(box, 1)
            box.currentIndexChanged.connect(self.refresh)
        layout.addWidget(self.pickers)
        self.cards = QWidget()
        grid = QGridLayout(self.cards)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(10)
        self.values = []
        for j, caption in enumerate((
            t("已实现收益率", "Realized return"), t("已实现最大回撤", "Realized drawdown"),
            t("平仓胜率", "Profitable exits"), t("最长连续亏损平仓", "Longest losing streak"),
            t("盈利总额 / 亏损总额", "Gross profit / loss"), t("平均持仓时长", "Mean holding time"),
            t("多头开仓金额占比", "Long entry share"), t("最大开仓金额占比", "Top entry share"),
            t("逆势加仓 / 全部加仓", "Adverse adds / all adds"),
        )):
            frame = QFrame()
            frame.setObjectName("card")
            column = QVBoxLayout(frame)
            column.setContentsMargins(15, 9, 15, 9)
            column.addWidget(label(caption, "caption"))
            value = label()
            value.setTextFormat(Qt.PlainText)
            value.setProperty("keepNativeLanguage", True)
            value.setStyleSheet("font-size: 18px; font-weight: 600")
            column.addWidget(value)
            self.values.append(value)
            grid.addWidget(frame, j//3, j%3)
            grid.setColumnStretch(j%3, 1)
        layout.addWidget(self.cards, 1)
        self.studio = studio_for(page)
        if self.studio:
            self.options = CardOptions(self.studio, self.en, self.refresh)
            layout.addWidget(self.options)
        self.preview = Preview()
        layout.addWidget(self.preview, 1)
        self.note = label("", "caption")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        bottom = QHBoxLayout()
        self.message = label("", "caption")
        self.message.setWordWrap(True)
        bottom.addWidget(self.message, 1)
        self.copy_btn = QPushButton(t("复制图片", "Copy image"))
        self.save_btn = QPushButton(t("保存 PNG", "Save PNG"))
        self.save_btn.setObjectName("primary")
        close = QPushButton(t("关闭", "Close"))
        for button, action in ((self.copy_btn, self.copy_image), (self.save_btn, self.save), (close, self.reject)):
            button.setAutoDefault(False)
            bottom.addWidget(button)
            button.clicked.connect(action)
        layout.addLayout(bottom)
        self.tabs.currentIndexChanged.connect(self.refresh)
        self.period.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def tr_text(self, zh, en):
        return en if self.en else zh

    def refresh(self):
        t = self.tr_text
        mode = self.tabs.currentIndex()
        poster = mode == 2
        selected = [self.main]
        if mode == 1:
            indices = dict.fromkeys(box.currentData() for box in self.boxes)
            selected.extend(self.samples[j] for j in indices if j >= 0)
        rows = compare(selected, self.period.currentData())
        missing = any(s.incomplete for s in selected)
        self.pickers.setVisible(mode == 1)
        self.cards.setVisible(mode == 0 and bool(rows))
        if self.studio:
            self.options.setVisible(poster)
        self.preview.setVisible(mode != 0 or not rows)
        self.preview.image = None
        self.preview.setAccessibleDescription("")
        self.preview.update()
        self.message.clear()
        self.copy_btn.setVisible(poster)
        self.save_btn.setVisible(poster)
        ready = bool(rows and rows[0].exits)
        self.copy_btn.setEnabled(ready)
        self.save_btn.setEnabled(ready)
        note = t("只计已观察的模拟成交，零滑点，未计手续费、资金费和浮盈亏。",
                 "Observed paper fills only. Zero slippage. No fees, funding or unrealized P&L.")
        if missing:
            note += t("  记录可能有缺口。", "  Records may be incomplete.")
        self.note.setText(note)
        if not rows:
            self.title.setText(t("没有共同观测时段，请调整对比对象或等待同步。",
                                 "No common time window. Change traders or wait for a sync."))
            return
        m = rows[0]
        if poster:
            self.title.setText(t("已隐藏昵称、ID 和金额。二维码指向 CopyDesk 的 GitHub 仓库。",
                                 "Names, IDs and amounts are hidden. The QR links to CopyDesk on GitHub."))
            if not ready:
                self.title.setText(t("所选时段没有匹配的平仓，无法生成海报。",
                                     "No matched exits for a poster in this period."))
                return
            style = self.studio.card_settings() if self.studio else {}
            period = interval(m, style.get("dates_only", False))
            self.preview.setAccessibleDescription(f"CopyDesk · {m.gain:+.2%} · {period}")
            self.preview.image = render(rows, [], self.en, poster=True, incomplete=missing, **style)
        elif mode == 1:
            self.title.setText(t("共同观测时段内的已实现盈亏 ÷ 各自初始本金",
                                 "Realized P&L in the shared window / each starting balance")
                               if len(rows) > 1 else t("当前仅一位交易员，添加其他模拟记录后可对比。",
                                                       "Showing one trader. Add paper histories to compare."))
            if not any(row.exits for row in rows):
                self.title.setText(t("共同观测时段内没有匹配的平仓。", "No matched exits in the shared window."))
                return
            self.preview.image = render(rows, [s.name for s in selected], self.en)
            self.preview.setAccessibleDescription("  ".join(
                f"{s.name} {pct(row.gain if row.exits else None)}" for s, row in zip(selected, rows)))
        else:
            exits = ("exit" if m.exits == 1 else "exits") if self.en else "笔平仓"
            self.title.setText(f"{self.main.name[:18]}   ·   {interval(m)}   ·   {m.exits} "
                               + exits)
            duration = m.average_seconds
            values = (f"{m.gain:+.2%}" if ready else "—", pct(m.drawdown) if ready else "—",
                      pct(m.win_rate), str(m.streak) if ready else "—",
                      f"{m.factor:.2f}" if m.factor is not None else "—",
                      "—" if duration is None else f"{duration/60:.1f} min" if duration < 3600
                      else f"{duration/3600:.1f} h", pct(m.long_share),
                      f"{m.largest}  {pct(m.concentration)}".strip(),
                      f"{m.adverse} / {m.adds}" if m.adds else "—")
            for lab, text in zip(self.values, values):
                lab.setText(text)
            self.message.setText(t("逆势加仓指多头低于持仓均价、空头高于持仓均价时加仓。无亏损时盈亏比显示为 —。",
                                   "Adverse adds are below average entry for longs or above it for shorts. "
                                   "Profit factor is undefined without losses."))

    def copy_image(self):
        if self.tabs.currentIndex() == 2 and self.preview.image is not None:
            QApplication.clipboard().setImage(self.preview.image)
            self.message.setText(self.tr_text("图片已复制", "Image copied"))

    def save(self):
        if self.tabs.currentIndex() != 2 or self.preview.image is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, self.save_btn.text(), "CopyDesk-Paper.png", "PNG (*.png)")
        if not path:
            return
        if not path.lower().endswith(".png"):
            path += ".png"
            if Path(path).exists() and QMessageBox.question(
                    self, self.save_btn.text(), self.tr_text("替换现有文件？", "Replace the file?")) != QMessageBox.Yes:
                return
        out = QSaveFile(path)
        if (out.open(QIODevice.WriteOnly) and self.preview.image.save(out, "PNG") and out.commit()):
            self.message.setText(self.tr_text("图片已保存", "Image saved"))
        else:
            QMessageBox.warning(self, self.save_btn.text(), self.tr_text("图片保存失败。", "Could not save PNG."))
