"""Empty states and proportional initial sizing for resizable trading tables."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter, QColor
from PySide6.QtWidgets import QTableWidget, QHeaderView
from theme_qss import CURRENT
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
        self.horizontalHeader().sectionResized.connect(self._columns_changed)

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
