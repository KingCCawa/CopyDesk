from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from ui.widgets import CheckBox
from ui import sounds
from PySide6.QtWidgets import QHBoxLayout
from PySide6.QtWidgets import QInputDialog
from PySide6.QtWidgets import QLineEdit
from PySide6.QtWidgets import QMessageBox
from PySide6.QtWidgets import QPushButton
from PySide6.QtWidgets import QTextEdit
from PySide6.QtWidgets import QVBoxLayout
from PySide6.QtWidgets import QWidget
from ui.widgets import ComboBox
from ui.widgets import MONO_FAMILY
from ui.widgets import hline
from ui.widgets import label
import threading


class OperationsMixin:
    def _selected_symbol(self, tree) -> str:
        row = tree.currentRow()
        if row < 0:
            return ""
        item = tree.item(row, 0)
        return item.text().strip() if item else ""

    def _is_managed_symbol(self, symbol: str) -> bool:
        """账本里有没有跟过这个品种；查不到按「没跟过」处理，
        宁可多弹一次确认，也别默默平掉用户自己的仓。"""
        try:
            filled = getattr(self.engine, "filled", {}) or {}
            return any(k[0] == symbol and float(v) > 0
                       for k, v in filled.items())
        except Exception:
            return False

    def _confirm_unmanaged(self, symbol: str) -> bool:
        """单笔平仓时，账本外的仓位要先问一句。一键全平不走这里。"""
        if self._is_managed_symbol(symbol):
            return True
        return QMessageBox.question(
            self, "确认平掉手动仓",
            f"{symbol} 这一笔不是本程序跟单开的，账本里没有记录。\n"
            "确认要平掉你自己持有的这一仓吗？\n"
            "只平这个品种，其他品种的仓位不动。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No) == QMessageBox.Yes

    def _confirm_live(self, what: str) -> bool:
        """实盘要二次确认；dry-run / testnet 直接做。"""
        if (self._broker_sig or ("",))[0] != "live":
            return True
        return QMessageBox.question(
            self, "确认实盘操作",
            f"即将在实盘账户{what}。\n这一步会真实下单，确定吗？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No) == QMessageBox.Yes

    def _manual_async(self, fn, what: str, *, epoch=None) -> None:
        """网络请求放后台线程；完成后主动刷新一次界面，不等下一轮轮询。"""
        broker = self.executor.binance
        if (epoch is not None and epoch != self._shown_epoch) or not self._account_matches():
            self.statusBar().showMessage("执行账户尚未同步，请先核对账户并刷新", 5000)
            return
        if not self._confirm_live(what):
            return

        def work():
            try:
                with self.monitor.lock:
                    if self.monitor.exit.is_set() or self.executor.binance is not broker:
                        self.events.put(("log", "WARN", "账户已切换或程序关闭，取消本次操作"))
                        return
                    ok, msg = fn()
            except Exception as e:
                ok, msg = False, f"{what}失败：{type(e).__name__}: {e}"
            self.events.put(("log", "INFO" if ok else "ERROR", msg))
            # 追单/平仓改了引擎与交易所状态，但挂单表/持仓表只在快照时重绘。
            # 这里主动请求一次刷新，否则用户要等下一轮轮询、或切个页面才看到
            # 变化 —— 感觉就是「点了没反应」。失败也刷：全平可能部分成功。
            self.events.put(("refresh_ui",))

        threading.Thread(target=work, daemon=True).start()

    def _cancel_selected_pending(self):
        symbol = self._selected_symbol(self.tree_pending)
        if not symbol:
            self._log("WARN", "先在挂单表里选一行再撤")
            return
        self._manual_async(lambda: self.engine.cancel_entry(symbol),
                           f"撤销 {symbol} 的入场挂单")

    def _chase_selected_pending(self):
        symbol = self._selected_symbol(self.tree_pending)
        if not symbol:
            self._log("WARN", "先在挂单表里选一行再追单")
            return
        self._manual_async(lambda: self.engine.chase_entry(symbol),
                           f"市价追单 {symbol}")

    def _close_selected(self, ratio: float = 1.0):
        epoch = self._shown_epoch
        symbol = self._selected_symbol(self.tree_pnl_pos)
        if not symbol:
            self._log("WARN", "先在持仓表里选一个品种再平")
            return
        if not self._confirm_unmanaged(symbol):
            return
        self._manual_async(
            lambda: self.engine.close_manual(symbol, ratio=ratio,
                                             allow_unmanaged=True),
            f"平掉 {symbol} 的仓位", epoch=epoch)

    def _close_all_positions(self):
        epoch = self._shown_epoch
        rows = (self._last_pnl or {}).get("pos_rows") or []
        symbols = [r.get("symbol") for r in rows if r.get("symbol")]
        if not symbols:
            self._log("WARN", "当前没有持仓")
            return
        # 一键全平现在也覆盖账本外的手动仓，先把范围说清楚再动手。
        if QMessageBox.question(
                self, "确认一键全平",
                f"将平掉概览里全部 {len(symbols)} 个品种的仓位，"
                "包括不是本程序跟单开的手动仓。\n"
                "只处理表格里列出的品种，账户里其他仓位不动。确定吗？",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No) != QMessageBox.Yes:
            return

        def run():
            done, fails = [], []
            for sym in symbols:
                ok, msg = self.engine.close_manual(sym, ratio=1.0,
                                                   allow_unmanaged=True)
                (done if ok else fails).append(msg)
            if not done:
                return False, "全平失败：" + "；".join(fails[:3])
            tail = f"；失败 {len(fails)} 笔：{fails[0]}" if fails else ""
            return True, f"已全平 {len(done)} 个品种{tail}"

        self._manual_async(run, f"一键平掉 {len(symbols)} 个品种", epoch=epoch)

    def _close_custom(self):
        epoch = self._shown_epoch
        symbol = self._selected_symbol(self.tree_pnl_pos)
        if not symbol:
            self._log("WARN", "先在持仓表里选一个品种再平")
            return
        have = 0.0
        for r in (self._last_pnl or {}).get("pos_rows") or []:
            if r.get("symbol") == symbol:
                have = float(r.get("qty") or 0.0)
                break
        if have <= 0:
            self._log("WARN", f"{symbol} 当前没有持仓")
            return
        qty, ok = QInputDialog.getDouble(
            self, "平仓数量", f"{symbol} 当前持有 {have:g} 张，平掉多少：",
            have / 2.0, 0.0, have, 6)
        if not ok or qty <= 0:
            return
        if not self._confirm_unmanaged(symbol):
            return
        self._manual_async(
            lambda: self.engine.close_manual(symbol, qty=qty,
                                             allow_unmanaged=True),
            f"平掉 {symbol} 的 {qty:g} 张", epoch=epoch)


    def _build_pending_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(8)
        self.pending_summary = label("当前无未成交挂单")
        self.pending_summary.setWordWrap(True)
        lay.addWidget(self.pending_summary)
        lay.addWidget(hline())
        self.tree_pending = self._table(
            ("品种", "方向", "数量", "挂单价", "杠杆", "已挂秒", "模式"),
            (120, 60, 95, 120, 55, 85, 105),
            (Qt.AlignLeft, Qt.AlignHCenter, Qt.AlignRight, Qt.AlignRight,
             Qt.AlignRight, Qt.AlignRight, Qt.AlignLeft))
        lay.addWidget(self.tree_pending, 1)

        prow = QHBoxLayout()
        prow.setSpacing(8)
        self.btn_cancel_pending = QPushButton("撤销选中挂单")
        self.btn_cancel_pending.setFixedWidth(132)
        self.btn_cancel_pending.setMinimumHeight(30)
        self.btn_cancel_pending.clicked.connect(self._cancel_selected_pending)
        prow.addWidget(self.btn_cancel_pending)
        self.btn_chase_pending = QPushButton("市价追单")
        self.btn_chase_pending.setFixedWidth(104)
        self.btn_chase_pending.setMinimumHeight(30)
        self.btn_chase_pending.setToolTip(
            "撤掉这张限价单，按当前市价把同样数量追进去。\n"
            "适合行情一路走掉、更优价等不到的情况。")
        self.btn_chase_pending.clicked.connect(self._chase_selected_pending)
        prow.addWidget(self.btn_chase_pending)
        hint = label("修改幅度不影响已有挂单。追单会撤单并按市价下单。", "help")
        hint.setWordWrap(True)
        prow.addWidget(hint, 1)
        lay.addLayout(prow)
        self.nb.addTab(page, "未成交挂单")

    def _build_log_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(8)

        filt = QHBoxLayout()
        filt.setSpacing(6)
        filt.addWidget(label("级别", "caption"))
        self.log_level = ComboBox()
        self.log_level.addItems(["ALL", "INFO", "WARN", "ERROR", "ACTION"])
        self.log_level.setFixedWidth(100)
        self.log_level.currentTextChanged.connect(lambda _: self._redraw_log())
        self._combos["log_level"] = self.log_level
        filt.addWidget(self.log_level)
        filt.addSpacing(10)
        filt.addWidget(label("关键字", "caption"))
        self.log_search = QLineEdit()
        self.log_search.setFixedWidth(200)
        self.log_search.textChanged.connect(lambda _: self._redraw_log())
        filt.addWidget(self.log_search)
        filt.addStretch(1)
        clear_btn = QPushButton("清空日志")
        clear_btn.setFixedWidth(92)
        clear_btn.clicked.connect(self.clear_log)
        filt.addWidget(clear_btn)
        lay.addLayout(filt)
        lay.addWidget(hline())

        self.tree_log = self._table(
            ("时间", "级别", "事件"), (85, 82, 620),
            (Qt.AlignLeft, Qt.AlignHCenter, Qt.AlignLeft))
        lay.addWidget(self.tree_log, 1)
        lay.addWidget(hline())
        self.log_status = label("", "caption")
        lay.addWidget(self.log_status)
        self.nb.addTab(page, "事件日志")


    def _build_announce_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(10)
        self.announcement_header = head
        self.sound_controls = QWidget()
        sound = QHBoxLayout(self.sound_controls)
        sound.setContentsMargins(0, 0, 0, 0)
        sound.setSpacing(10)
        head.addWidget(label("播报提示音", "caption"))
        head.addWidget(self.sound_controls)
        self.cb_sound = CheckBox("声音提示")
        self.cb_sound.setChecked(bool(self.cfg["sound_enabled"]))
        self._checks["sound_enabled"] = self.cb_sound
        sound.addWidget(self.cb_sound)
        self.tone_box = ComboBox()
        for key, (caption, *_) in sounds.TONES.items():
            self.tone_box.addItem(caption, key)
        self.tone_box.setCurrentIndex(max(0, self.tone_box.findData(self.cfg["sound_tone"])))
        self.tone_box.setAccessibleName("播报提示音")
        self._combos["sound_tone"] = self.tone_box
        self.tone_box.currentIndexChanged.connect(self._save_sound)
        self.cb_sound.toggled.connect(self._save_sound)
        sound.addWidget(self.tone_box)
        test_sound = QPushButton("试听")
        test_sound.setFixedWidth(56)
        test_sound.clicked.connect(lambda: self._play_sound(preview=True))
        sound.addWidget(test_sound)
        head.addStretch(1)
        clear_btn = QPushButton("清空播报")
        clear_btn.setFixedWidth(92)
        clear_btn.clicked.connect(self.clear_announce)
        head.addWidget(clear_btn)
        lay.addLayout(head)
        lay.addWidget(hline())

        self.announce_text = QTextEdit()
        self.announce_text.setReadOnly(True)
        self.announce_text.setPlaceholderText("开始监控后，这里会显示币安带单员的新操作。提示音选择会自动保存。")
        self.announce_text.setFont(QFont(MONO_FAMILY, 9))
        self.announce_text.setLineWrapMode(QTextEdit.WidgetWidth)
        lay.addWidget(self.announce_text, 1)
        self.nb.addTab(page, "操作播报")

    # ---------- 主题 ----------
