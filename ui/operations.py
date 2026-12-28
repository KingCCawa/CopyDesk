from __future__ import annotations

from dataclasses import dataclass
from core.messages import RefreshRequested
from math import isfinite

import i18n
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from ui.widgets import CheckBox
from ui import sounds
from ui.protective_stop import REDUCTION_NOTE, StopControls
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


@dataclass(frozen=True)
class _CloseScope:
    symbol: str
    side: str
    quantity: float
    managed: float
    pending_id: str
    stop_id: str


class OperationsMixin(StopControls):
    def _retry_proof(self):
        epoch = self._shown_epoch
        choices = sorted(self.engine.journal.proof_errors)
        if not choices:
            return
        key, ok = QInputDialog.getItem(self, i18n.translate("重新核对成交"), i18n.translate("选择合约与方向"), choices, 0, False)
        if not ok:
            return
        def check():
            if key not in self.engine.journal.proof_errors:
                return False, "状态已更新，请刷新"
            symbol, side = key.split("|")
            if not self.engine.verify_inventory(symbol, side):
                return False, "尚未核实，详情见风控中心"
            return True, f"{symbol} {side} 已核实，托管量 {self.engine.managed_book(symbol, side):g} 张"
        self._manual_async(check, "重新核对成交", epoch=epoch, read_only=True)

    def _manage_residual(self):
        epoch = self._shown_epoch
        pending = {s: r for s, r in self.engine.journal.residuals.copy().items()
                   if s not in self.engine.journal.active}
        if not pending:
            return
        symbol, ok = QInputDialog.getItem(self, i18n.translate("处理平仓余量"), i18n.translate("选择合约"), sorted(pending), 0, False)
        if not ok:
            return
        row = pending[symbol]
        scope = "托管仓位" if row["managed"] else "个人手动仓位"
        detail = f"{symbol} {row['side']} · {scope} · 剩余 {row['qty']:g} 张"
        choices = [i18n.translate("补平余量"), i18n.translate("结束本次处理，保留仓位")]
        choice, ok = QInputDialog.getItem(self, i18n.translate("选择操作"), i18n.translate(detail), choices, 0, False)
        if not ok:
            return
        keep = choice == choices[1]
        warning = ("本次不发单。后续信号和风控仍可能减仓，已有风险锁会保留。" if keep else
                   "按市价减仓，实际成交价和数量可能不同。")
        if QMessageBox.question(self, i18n.translate("确认处理平仓余量"), i18n.translate(f"{detail}\n{warning}\n确认{choice}吗？"),
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self._manual_async(lambda: self.engine.resolve_residual(symbol, row["cid"], keep=keep),
                           f"{choice} · {detail}", epoch=epoch, read_only=keep)

    def _selected_symbol(self, tree) -> str:
        row = tree.currentRow()
        if row < 0:
            return ""
        item = tree.item(row, 0)
        return item.text().strip() if item else ""

    def _close_scope(self, symbol: str) -> _CloseScope | None:
        rows = [r for r in (self._last_pnl or {}).get("pos_rows") or []
                if r.get("symbol") == symbol]
        if not rows or len({r.get("side") for r in rows}) != 1:
            return None
        side = rows[0].get("side")
        quantity = float(rows[0].get("qty") or 0)
        if side not in ("LONG", "SHORT") or not isfinite(quantity) or quantity <= 0:
            return None
        # The entry ledger includes reservations and quantities manually retired
        # to prevent a buyback. Neither establishes ownership of the visible lot.
        managed = self.engine.managed_book(symbol, side)
        pending = self.engine.pending.get(symbol)
        if pending and self.engine._sym_side(pending.side) == side:
            managed -= pending.qty
        return _CloseScope(symbol, side, quantity, max(0.0, round(managed, 12)),
                           str(pending.order_id) if pending else "",
                           self.engine.protective_stops[symbol]["cid"] if self.engine.stop_outstanding(symbol) else "")

    def _execute_close(self, scope, quantity, *, allow_unmanaged):
        # Recheck under the worker's monitor lock. A managed-only click must
        # never turn into permission to sell the user's own inventory.
        if self._close_scope(scope.symbol) != scope:
            return False, f"{scope.symbol} 持仓或委托已变化，请刷新后重新确认"
        return self.engine.close_manual(scope.symbol, qty=quantity, expected_side=scope.side,
                                        allow_unmanaged=allow_unmanaged)

    def _confirm_live(self, what: str) -> bool:
        """实盘要二次确认；dry-run / testnet 直接做。"""
        if (self._broker_sig or ("",))[0] != "live":
            return True
        return QMessageBox.question(
            self, i18n.translate("确认实盘操作"),
            i18n.translate(f"即将在实盘账户{what}。\n操作会更改真实交易委托，确定吗？"),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No) == QMessageBox.Yes

    def _manual_async(self, fn, what: str, *, epoch=None, read_only=False) -> None:
        """网络请求放后台线程；完成后主动刷新一次界面，不等下一轮轮询。"""
        broker = self.executor.binance
        if (epoch is not None and epoch != self._shown_epoch) or not self._account_matches():
            self.statusBar().showMessage(i18n.translate("执行账户尚未同步，请先核对账户并刷新"), 5000)
            return
        if not read_only and not self._confirm_live(what):
            return

        def work():
            try:
                with self.monitor.lock:
                    if (self.monitor.exit.is_set() or self.executor.binance is not broker
                            or (epoch is not None and epoch != self._shown_epoch)):
                        self.events.put(("log", "WARN", "账户已切换或程序关闭，取消本次操作"))
                        return
                    ok, msg = fn()
            except Exception as e:
                ok, msg = False, f"{what}失败：{type(e).__name__}: {e}"
            self.events.put(("log", "INFO" if ok else "ERROR", msg))
            # 追单/平仓改了引擎与交易所状态，但挂单表/持仓表只在快照时重绘。
            # 这里主动请求一次刷新，否则用户要等下一轮轮询、或切个页面才看到
            # 变化 —— 感觉就是「点了没反应」。失败也刷：全平可能部分成功。
            self.events.put(RefreshRequested())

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

    def _close_selected(self, ratio: float = 1.0, *, custom=False):
        epoch = self._shown_epoch
        symbol = self._selected_symbol(self.tree_pnl_pos)
        if not symbol:
            self._log("WARN", "先在持仓表里选一个品种再平")
            return
        scope = self._close_scope(symbol)
        if scope is None:
            self._log("WARN", f"{symbol} 持仓数量或方向不明确，请刷新后核对")
            return
        direction = "多仓" if scope.side == "LONG" else "空仓"
        limit = min(scope.quantity, scope.managed) if scope.managed else scope.quantity
        quantity = limit * ratio
        if custom:
            quantity, ok = QInputDialog.getDouble(
                self, i18n.translate("平仓数量"), i18n.translate(f"{symbol} {direction}共 {scope.quantity:g} 张，本次最多平 {limit:g} 张"),
                limit / 2.0, 0.0, limit, 6)
            if not ok or quantity <= 0:
                return
        if scope.stop_id and QMessageBox.question(
                self, i18n.translate("确认减仓并撤销止损"), i18n.translate(f"{symbol} {direction}。{REDUCTION_NOTE}继续吗？"),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        allow_unmanaged = False
        if not scope.managed:
            allow_unmanaged = QMessageBox.question(
                self, i18n.translate("确认平掉手动仓"),
                i18n.translate(f"{symbol} {direction}共 {scope.quantity:g} 张，尚无已确认的托管份额。\n"
                f"是否允许平掉你的手动仓，最多 {quantity:g} 张？其他品种不受影响。"),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes
            if not allow_unmanaged:
                return
        self._manual_async(
            lambda: self._execute_close(scope, quantity, allow_unmanaged=allow_unmanaged),
            f"平掉 {symbol} {direction}，最多 {quantity:g} 张", epoch=epoch)

    def _close_custom(self):
        self._close_selected(custom=True)

    def _close_all_positions(self):
        epoch = self._shown_epoch
        rows = (self._last_pnl or {}).get("pos_rows") or []
        symbols = dict.fromkeys(r["symbol"] for r in rows if r.get("symbol"))
        if not symbols:
            self._log("WARN", "当前没有持仓")
            return
        scopes = {sym: self._close_scope(sym) for sym in symbols}
        if QMessageBox.question(
                self, i18n.translate("确认批量平仓"),
                i18n.translate(f"将处理概览里的 {len(symbols)} 个品种，最多平掉表内数量。\n"
                "同向混仓只平托管份额。仅有手动仓时也会平仓。"
                "方向不明或持仓已变化的品种会跳过。"
                + ("\n" + REDUCTION_NOTE if any(scope and scope.stop_id for scope in scopes.values()) else "")
                + "\n确定吗？"),
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No) != QMessageBox.Yes:
            return

        def run():
            done, fails = [], []
            for sym, scope in scopes.items():
                if scope is None:
                    fails.append(f"{sym} 持仓数量或方向不明确")
                    continue
                ok, msg = self._execute_close(scope, scope.quantity,
                                              allow_unmanaged=not scope.managed)
                (done if ok else fails).append(msg)
            if not done:
                return False, "批量平仓未成交，" + "；".join(fails[:3])
            tail = f"；跳过或失败 {len(fails)} 个品种，{fails[0]}" if fails else ""
            return True, f"{len(done)} 个品种有平仓成交，请核对剩余仓位{tail}"

        self._manual_async(run, f"批量平仓，共 {len(symbols)} 个品种", epoch=epoch)

    def _build_pending_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(8)
        self.pending_summary = label("当前无未成交挂单")
        self.pending_summary.setWordWrap(True)
        header = QHBoxLayout()
        header.addWidget(self.pending_summary, 1)
        self.btn_manage_stops = QPushButton("管理交易所止损")
        self.btn_manage_stops.setToolTip("可查询或撤销本程序登记的止损单，空仓后仍可核对")
        self.btn_manage_stops.clicked.connect(lambda: self._manage_stops())
        header.addWidget(self.btn_manage_stops)
        lay.addLayout(header)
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
        alerts = QPushButton("通知")
        alerts.setToolTip("配置消息通知")
        alerts.clicked.connect(self._open_notifications)
        sound.addWidget(alerts)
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
