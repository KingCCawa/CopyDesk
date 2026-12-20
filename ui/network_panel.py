from threading import Thread
from ui.widgets import ComboBox
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout,
                               QLabel, QLineEdit, QPushButton)
from network.routes import Route, probe


class NetworkPanel(QWidget):
    finished = Signal(str)

    def __init__(self, cfg):
        super().__init__()
        panel = QVBoxLayout(self)
        panel.setContentsMargins(0, 0, 0, 0)
        panel.setSpacing(10)
        row = QHBoxLayout()
        self.mode = ComboBox()
        for label, key in (("自动选择", "auto"), ("仅系统代理", "system"),
                           ("自定义代理", "custom"), ("仅直连", "direct")):
            self.mode.addItem(label, key)
        self.mode.setCurrentIndex(max(0, self.mode.findData(cfg.get("route_mode", "auto"))))
        self.address = QLineEdit(str(cfg.get("route_address") or ""))
        self.address.setPlaceholderText("socks5://127.0.0.1:20122")
        self.address.setClearButtonEnabled(True)
        self.test = QPushButton("测试连接")
        for widget in (self.mode, self.address, self.test):
            row.addWidget(widget)
        panel.addLayout(row)
        self.status = QLabel()
        self.status.setWordWrap(True)
        panel.addWidget(self.status)
        self.mode.currentIndexChanged.connect(self.update_hint)
        self.test.clicked.connect(self.check)
        self.finished.connect(self.show_result)
        self.update_hint()

    def route(self):
        return Route(self.mode.currentData(), self.address.text().strip())

    def update_hint(self):
        mode = self.mode.currentData()
        self.address.setEnabled(mode == "custom")
        self.status.setText(dict(auto="优先使用环境变量和系统代理，未配置时直连。",
            system="读取系统或环境代理。没有代理时停止请求。",
            custom="支持 HTTP、HTTPS、SOCKS5。代理失败时不会切换直连。",
            direct="忽略系统代理。操作系统的 TUN 路由仍可能生效。")[mode])

    def show_result(self, message):
        self.test.setEnabled(True)
        self.status.setText(message)

    def check(self):
        route = self.route()
        self.test.setEnabled(False)
        self.status.setText("正在测试公开接口…")
        def run():
            try:
                result = probe(route)
            except ValueError as exc:
                result = str(exc)
            try:
                self.finished.emit(result)
            except RuntimeError:
                pass
        Thread(target=run, daemon=True).start()
