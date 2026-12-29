"""Shared keyboard, clipboard and layout behavior for trading tables."""
import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter, QColor, QContextMenuEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QMenu, QTableWidget, QHeaderView
from theme_qss import CURRENT
from ui.table_find import TableFind
import i18n


class DataTable(QTableWidget):
    def __init__(self, heads, widths, stretch_last, *, samples=None):
        super().__init__(0, len(heads))
        self._hint = "暂无记录"
        self._widths = widths
        self._samples = samples or {}
        self._stretch_last = stretch_last
        self._auto = True
        self._resizing = False
        self._find = None
        shortcut = QShortcut(QKeySequence.Find, self)
        shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        shortcut.activated.connect(self.find_text)
        self.horizontalHeader().sectionResized.connect(self._columns_changed)

    def find_text(self):
        if self._find is None:
            self._find = TableFind(self)
        self._find.begin()

    def visible_columns(self):
        header = self.horizontalHeader()
        columns = (header.logicalIndex(i) for i in range(header.count()))
        return [col for col in columns if not self.isColumnHidden(col)]

    def row_text(self, row, *, header=False):
        if not header and (not 0 <= row < self.rowCount() or self.isRowHidden(row)):
            return ""
        values = []
        for col in self.visible_columns():
            item = self.horizontalHeaderItem(col) if header else self.item(row, col)
            text = re.sub(r"[\t\r\n]+", " ", item.text()) if item else ""
            # Keep formulas literal when pasted into a spreadsheet.
            if text.lstrip().startswith(("=", "@", "+", "-")) and not re.fullmatch(
                    r"[+-][\d,.]+%?", text.strip()):
                text = "'" + text
            values.append(text)
        return "\t".join(values) if any(values) else ""

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_C and event.modifiers() == (Qt.ControlModifier | Qt.ShiftModifier):
            text = self.row_text(self.currentRow())
            if text:
                QApplication.clipboard().setText(text)
            return
        if self._find and self._find.isVisible():
            if event.key() == Qt.Key_Escape:
                self._find.dismiss()
                return
            if event.key() == Qt.Key_F3:
                self._find.refresh(-1 if event.modifiers() & Qt.ShiftModifier else 1)
                return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event):
        keyboard = event.reason() == QContextMenuEvent.Keyboard
        index = self.currentIndex() if keyboard else self.indexAt(event.pos())
        # Use the displayed snapshot even if the next poll replaces the row.
        visible = (index.isValid() and not self.isRowHidden(index.row())
                   and not self.isColumnHidden(index.column()))
        text = index.data(Qt.DisplayRole) if visible else None
        row = self.row_text(index.row())
        headers = self.row_text(index.row(), header=True)
        menu = QMenu(self)
        cell = menu.addAction(i18n.translate("复制单元格"))
        cell.setEnabled(text is not None and str(text) != "")
        copy_row = QKeySequence("Ctrl+Shift+C").toString(QKeySequence.NativeText)
        line = menu.addAction(i18n.translate("复制可见行") + "\t" + copy_row)
        line.setEnabled(bool(row))
        labelled = menu.addAction(i18n.translate("连同表头复制"))
        labelled.setEnabled(bool(row and headers))
        menu.addSeparator()
        shortcut = QKeySequence(QKeySequence.Find).toString(QKeySequence.NativeText)
        find = menu.addAction(i18n.translate("查找当前表格") + "\t" + shortcut)
        reset = menu.addAction(i18n.translate("恢复默认列宽"))
        at = self.viewport().mapToGlobal(self.visualRect(index).center()) if keyboard else event.globalPos()
        selected = menu.exec(at)
        if selected == cell:
            QApplication.clipboard().setText(str(text))
        elif selected == line:
            QApplication.clipboard().setText(row)
        elif selected == labelled:
            QApplication.clipboard().setText(headers + "\n" + row)
        elif selected == find:
            self.find_text()
        elif selected == reset:
            self._auto = True
            self._fit_columns()
        menu.deleteLater()

    def setEmptyHint(self, hint):
        self._hint = hint
        self.viewport().update()

    def _columns_changed(self, column, before, after):
        if (self.isVisible() and not self._resizing and
                self.horizontalHeader().sectionResizeMode(column) == QHeaderView.Interactive
                and self.horizontalHeader().underMouse()):
            self._auto = False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._find is not None:
            self._find.place()
        self._fit_columns()

    def _fit_columns(self):
        if not self._auto or self._resizing:
            return
        self._resizing = True
        try:
            area = self.viewport().width()
            # Keep the last column visible when the table overflows horizontally.
            header = self.horizontalHeader()
            ratio = max(.91, (area-2)/sum(self._widths))
            for i, base in enumerate(self._widths):
                if self._stretch_last and i == len(self._widths)-1:
                    flexible = area >= sum(self._widths)*.91 or base >= 400
                    header.setSectionResizeMode(i, QHeaderView.Stretch if flexible else QHeaderView.Interactive)
                    if flexible:
                        break
                minimum = 48
                if i in self._samples:
                    minimum = max(minimum, self.fontMetrics().horizontalAdvance(self._samples[i]) + 24)
                self.setColumnWidth(i, max(minimum, int(base*ratio)))
        finally:
            self._resizing = False

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.rowCount() and self._hint:
            p = QPainter(self.viewport())
            p.setPen(QColor(CURRENT["FAINT"]))
            p.drawText(self.viewport().rect(), Qt.AlignCenter, i18n.translate(self._hint))
            p.end()
