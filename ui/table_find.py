"""Search the rows currently on screen without changing filters or activating cells."""
from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton

import i18n


class TableFind(QFrame):
    def __init__(self, table):
        super().__init__(table)
        self.table = table
        self.setObjectName("tableFind")
        row = QHBoxLayout(self)
        row.setContentsMargins(5, 2, 4, 2)
        row.setSpacing(4)
        self.query = QLineEdit()
        self.query.setClearButtonEnabled(True)
        self.query.setMinimumWidth(40)
        self.query.installEventFilter(self)
        row.addWidget(self.query, 1)
        self.count = QLabel()
        row.addWidget(self.count)
        self.buttons = []
        for glyph, action in (("↑", lambda: self.refresh(-1)), ("↓", lambda: self.refresh(1)),
                              ("×", self.dismiss)):
            button = QPushButton(glyph)
            button.setAutoDefault(False)
            button.setFocusPolicy(Qt.NoFocus)
            button.setCursor(Qt.PointingHandCursor)
            button.setFixedSize(26, 26)
            button.clicked.connect(action)
            row.addWidget(button)
            self.buttons.append(button)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.refresh)
        self.query.textChanged.connect(self._edited)
        self.new_query = False
        table.currentCellChanged.connect(self.invalidate)
        model = table.model()
        for signal in (model.dataChanged, model.rowsInserted, model.rowsRemoved,
                       model.modelReset, model.layoutChanged, table.horizontalHeader().geometriesChanged,
                       table.verticalHeader().geometriesChanged):
            signal.connect(self.invalidate)

    def place(self):
        width = min(380, self.table.width())
        self.setGeometry(self.table.width() - width, 0, width, 34)
        self.raise_()

    def begin(self):
        title = i18n.translate("查找当前表格")
        self.query.setPlaceholderText(title)
        self.query.setAccessibleName(title)
        for button, key in zip(self.buttons, ("上一个匹配项", "下一个匹配项", "关闭查找")):
            button.setToolTip(i18n.translate(key))
            button.setAccessibleName(button.toolTip())
        self.place()
        self.show()
        self.query.setFocus()
        self.query.selectAll()
        self.refresh()

    def dismiss(self):
        self.hide()
        self.table.setFocus()

    def hideEvent(self, event):
        self.timer.stop()
        self.new_query = False
        self.query.clear()
        super().hideEvent(event)

    def _edited(self):
        if self.isVisible():
            self.new_query = True
            self.timer.start(100)

    def invalidate(self):
        if self.isVisible() and self.query.text() and not self.timer.isActive():
            self.timer.start(160)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.KeyPress:
            if event.key() == Qt.Key_Escape:
                self.dismiss()
                return True
            if event.key() in (Qt.Key_Enter, Qt.Key_Return, Qt.Key_F3, Qt.Key_Up, Qt.Key_Down):
                reverse = event.key() == Qt.Key_Up or event.modifiers() & Qt.ShiftModifier
                self.refresh(-1 if reverse else 1)
                return True
        return super().eventFilter(obj, event)

    def matches(self, terms):
        table = self.table
        columns = table.visible_columns()
        for row in range(table.rowCount()):
            if table.isRowHidden(row):
                continue
            texts = [(col, item.text().casefold()) for col in columns
                     if (item := table.item(row, col)) is not None]
            if all(any(term in text for _, text in texts) for term in terms):
                yield row, next(col for col, text in texts if terms[0] in text)

    def refresh(self, direction=0):
        self.timer.stop()
        terms = self.query.text().casefold().split()
        matches = list(self.matches(terms)) if terms else []
        for button in self.buttons[:2]:
            button.setEnabled(bool(matches))
        row = self.table.currentRow()
        index = next((i for i, (r, _) in enumerate(matches) if r == row), -1)
        # Passive data refresh must never move a user's selection.
        if matches and (self.new_query or direction):
            if self.new_query or index < 0:
                index = len(matches) - 1 if direction < 0 else 0
            else:
                index = (index + direction) % len(matches)
            r, col = matches[index]
            self.table.setCurrentCell(r, col)
            self.table.scrollToItem(self.table.item(r, col))
        self.new_query = False
        self.count.setText(f"{index+1}/{len(matches)}" if terms else "")
