"""Mutually exclusive, keyboard-accessible Qt controls for short option sets."""
from PySide6.QtCore import Signal, Qt
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QPushButton


class Segments(QFrame):
    currentIndexChanged = Signal(int)

    def __init__(self, items, *, selected=0, name="", compact=False):
        super().__init__()
        self.setObjectName("rangePicker" if compact else "segments")
        self.setAccessibleName(name)
        self._options = tuple(items)
        self._group = QButtonGroup(self)
        layout = QHBoxLayout(self)
        layout.setSpacing(2)
        layout.setContentsMargins(3, 3, 3, 3)
        for index, (caption, data) in enumerate(self._options):
            button = QPushButton(caption)
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.setFocusPolicy(Qt.StrongFocus)
            self._group.addButton(button, index)
            layout.addWidget(button, 1)
        self.setCurrentIndex(selected)
        self._group.idToggled.connect(self._on_change)

    def _on_change(self, index, checked):
        if checked:
            self.currentIndexChanged.emit(index)

    def setCurrentIndex(self, index):
        self._group.button(index).setChecked(True)

    def currentIndex(self):
        return self._group.checkedId()

    def currentData(self):
        return self._options[self.currentIndex()][1]

    def count(self):
        return len(self._options)


class PricePolicy(Segments):
    toggled = Signal(bool)

    def __init__(self):
        super().__init__([("更优价", True), ("滑点容差", False)], name="入场价格策略")
        self.currentIndexChanged.connect(lambda *_: self.toggled.emit(self.isChecked()))

    def isChecked(self):
        return self.currentData()

    def setChecked(self, checked):
        self.setCurrentIndex(0 if checked else 1)
