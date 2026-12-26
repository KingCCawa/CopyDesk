"""Read-only Binance portfolio search. A selection only fills the draft field."""
import threading
import i18n

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLineEdit, QPushButton,
                               QTableWidgetItem, QVBoxLayout)
from ui.table import DataTable
from ui.widgets import label


class LeadPicker(QDialog):
    loaded = Signal(list, int, str)

    def __init__(self, parent):
        super().__init__(parent)
        self.resize(710, 510)
        self.setWindowTitle(i18n.translate("CopyDesk · 币安带单员"))
        self.loaded.connect(self._finish, Qt.QueuedConnection)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)
        top = QHBoxLayout()
        self.keyword = QLineEdit()
        self.keyword.setPlaceholderText("输入昵称搜索，留空查看公开榜单")
        self.keyword.setMaxLength(64)
        self.keyword.returnPressed.connect(self.search)
        self.search_btn = QPushButton("搜索")
        self.search_btn.clicked.connect(self.search)
        top.addWidget(self.keyword, 1)
        top.addWidget(self.search_btn)
        layout.addLayout(top)
        titles = ["昵称", "跟单人数", "带单员 ID"]
        self.grid = DataTable(titles, [240, 110, 235], False)
        self.grid.setHorizontalHeaderLabels(titles)
        self.grid.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.grid.setSelectionMode(DataTable.SingleSelection)
        self.grid.setSelectionBehavior(DataTable.SelectRows)
        self.grid.setEditTriggers(DataTable.NoEditTriggers)
        self.grid.verticalHeader().hide()
        self.grid.verticalHeader().setDefaultSectionSize(36)
        self.grid.setShowGrid(False)
        self.grid.cellDoubleClicked.connect(self.choose)
        layout.addWidget(self.grid, 1)
        self.note = label("按管理规模排序。选择后需另行点击「应用带单员」。", "caption")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        foot = QHBoxLayout()
        self.prev = QPushButton("上一页")
        self.next = QPushButton("下一页")
        self.prev.clicked.connect(lambda: self.fetch(self.page - 1))
        self.next.clicked.connect(lambda: self.fetch(self.page + 1))
        self.count = label("", "caption")
        self.select_btn = QPushButton("填入 ID")
        self.select_btn.setProperty("role", "accent")
        self.select_btn.clicked.connect(self.choose)
        for btn in (self.search_btn, self.prev, self.next, self.select_btn):
            btn.setAutoDefault(False)
        for w in (self.prev, self.count, self.next):
            foot.addWidget(w)
        foot.addStretch()
        foot.addWidget(self.select_btn)
        layout.addLayout(foot)
        self.grid.itemSelectionChanged.connect(
            lambda: self.select_btn.setEnabled(bool(self.grid.selectedItems())))
        i18n.apply_widget(self)
        self.search()

    def choose(self, *_):
        row = self.grid.currentRow()
        if row >= 0 and self.grid.selectedItems():
            self.selected_id = self.grid.item(row, 2).text()
            self.accept()

    def search(self):
        self.query = self.keyword.text().strip()
        self.fetch(1)

    def fetch(self, page):
        from api_feed import public_portfolios
        self.page = page
        self.grid.setRowCount(0)
        self.grid.setEmptyHint("正在查询币安公开带单员…")
        for w in (self.search_btn, self.keyword, self.prev, self.next, self.select_btn):
            w.setEnabled(False)
        query = self.query

        def run():
            try:
                rows, count = public_portfolios(query, page)
                result = rows, count, ""
            except Exception as exc:
                result = [], 0, f"查询失败（{type(exc).__name__}），可直接粘贴带单链接或 ID"
            try:
                self.loaded.emit(*result)
            except RuntimeError:
                pass

        threading.Thread(target=run, daemon=True).start()

    def _finish(self, rows, count, error):
        self.grid.setEmptyHint(error or "没有匹配的公开带单员")
        self.grid.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j, value in enumerate(row):
                item = QTableWidgetItem(value)
                if j == 0:
                    item.setData(Qt.UserRole + 102, True)
                self.grid.setItem(i, j, item)
        self.count.setText(f"Page {self.page} · {count} traders" if i18n.get_language() == "en"
                           else f"第 {self.page} 页 · 共 {count} 个项目")
        self.prev.setEnabled(self.page > 1)
        self.next.setEnabled(bool(rows) and self.page * 20 < count)
        self.search_btn.setEnabled(True)
        self.keyword.setEnabled(True)
        self.keyword.setFocus()
