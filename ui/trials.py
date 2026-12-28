"""Separate zero-slippage paper portfolios. No connection to the order engine."""
from datetime import datetime
import math
import threading
import time

from PySide6.QtGui import QColor, QIcon
from PySide6.QtCore import QIODevice, QSaveFile, QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtWidgets import QDialog
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLineEdit, QMessageBox, QPushButton,
                               QVBoxLayout, QWidget)

import i18n
from core import desktop
from core.targets import binance_id
from feed import EXAMPLE_PORTFOLIO_ID
from simulation.paper_store import backup_original, decode_ledger, fingerprint
from simulation.trial import Trial, snapshot, weekly_attribution
from ui.chart import EquityCurve
from ui.navigation import icon
from ui.segments import Segments
from ui.widgets import card, label, scroll_host


def money(x):
    return "—" if x is None else f"{x:+,.2f}"


def local(ts):
    return datetime.fromtimestamp(ts).strftime("%m-%d %H:%M:%S") if ts else "—"


class TrialPage(QWidget):
    loaded = Signal(int, object, object)

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.trials = []
        self.recovery = None
        self.verified = False
        self.extras = []
        self.cursor = 0
        self.batch = ()
        self.results = []
        self.view_indices = []
        self.sort_column = None
        self.descending = False
        self.errors = {}
        self.quotes = {}
        self.running = self.busy = False
        self.epoch = 0
        self.path = desktop.DATA / "paper-trials.json" if app._config_writable else None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.poll)
        self.loaded.connect(self.finish, Qt.QueuedConnection)
        wrapper = QVBoxLayout(self)
        wrapper.setContentsMargins(0, 0, 0, 0)
        area, host = scroll_host()
        wrapper.addWidget(area)
        body = QVBoxLayout(host)
        body.setContentsMargins(0, 0, 4, 0)
        body.setSpacing(10)
        box, form = card(14)
        form.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(label("零滑点模拟跟单", "h2"))
        head.addStretch()
        self.status = label("", "accent")
        self.status.setProperty("keepNativeLanguage", True)
        head.addWidget(self.status)
        self.more = QPushButton()
        self.more.setObjectName("starButton")
        self.more.setProperty("keepNativeLanguage", True)
        self.more.clicked.connect(self.manage)
        head.addWidget(self.more)
        form.addLayout(head)
        description = label("每人独立模拟，按公开成交均价开平仓。仅读取公开数据，不会下单。", "caption")
        description.setWordWrap(True)
        form.addWidget(description)
        params = QHBoxLayout()
        params.addWidget(label("每人本金", "caption"))
        self.amount = QLineEdit("1000")
        self.amount.setFixedWidth(94)
        self.amount.setAccessibleName("每人本金")
        params.addWidget(self.amount)
        params.addWidget(label("USDT", "caption"))
        params.addStretch()
        self.mode = Segments([("从现在开始", False), ("含近期订单", True)], compact=True)
        self.mode.setMinimumWidth(242)
        params.addWidget(self.mode)
        form.addLayout(params)
        traders = QHBoxLayout()
        self.inputs = []
        self.pickers = []
        for i in range(3):
            edit = QLineEdit()
            edit.setPlaceholderText("链接或 ID")
            edit.setClearButtonEnabled(True)
            edit.setMinimumWidth(64)
            edit.setAccessibleName(f"Trader {i+1}")
            traders.addWidget(edit, 1)
            pick = QPushButton("榜单")
            pick.setObjectName("textAction")
            pick.clicked.connect(lambda checked=False, index=i: self.pick(index))
            traders.addWidget(pick)
            self.inputs.append(edit)
            self.pickers.append(pick)
        form.addLayout(traders)
        self.comparison = QWidget()
        filters = QHBoxLayout(self.comparison)
        filters.setContentsMargins(0, 0, 0, 0)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("搜索昵称或 ID")
        self.search.setToolTip("表格排序不改变同步顺序和周报编号。")
        self.search.setAccessibleName("搜索昵称或 ID")
        self.search.setMinimumWidth(80)
        self.search.setMaximumWidth(260)
        filters.addWidget(self.search, 1)
        self.visible_count = label("", "caption")
        filters.addWidget(self.visible_count)
        filters.addStretch()
        hint = label("点击表头排序", "caption")
        hint.setToolTip("表格排序不改变同步顺序和周报编号。")
        filters.addWidget(hint)
        self.reset_view = QPushButton("清除筛选和排序")
        self.reset_view.setToolTip("表格排序不改变同步顺序和周报编号。")
        self.reset_view.setObjectName("textAction")
        self.reset_view.clicked.connect(self.clear_view)
        filters.addWidget(self.reset_view)
        form.addWidget(self.comparison)
        controls = QHBoxLayout()
        self.note = label("", "caption")
        self.note.setWordWrap(True)
        self.note.setMinimumWidth(0)
        controls.addWidget(self.note, 1)
        self.clear_btn = QPushButton("重置模拟跟单")
        self.clear_btn.clicked.connect(self.reset)
        controls.addWidget(self.clear_btn)
        self.start_btn = QPushButton()
        self.start_btn.setProperty("role", "accent")
        self.start_btn.clicked.connect(self.toggle)
        controls.addWidget(self.start_btn)
        form.addLayout(controls)
        self.storage_warning = label("模拟跟单记录无法读写，新数据仅本次有效。", "warn")
        self.storage_warning.setWordWrap(True)
        self.storage_warning.hide()
        recovery_row = QHBoxLayout()
        recovery_row.addWidget(self.storage_warning, 1)
        self.recover_btn = QPushButton("备份并恢复")
        self.recover_btn.clicked.connect(self.recover_ledger)
        self.recover_btn.hide()
        recovery_row.addWidget(self.recover_btn)
        form.addLayout(recovery_row)
        body.addWidget(box)

        left, right = Qt.AlignLeft, Qt.AlignRight
        self.summary = app._table(
            ("带单员", "模拟收益率", "总盈亏", "已实现", "浮动盈亏", "已实现回撤", "模拟笔数", "最近同步"),
            (116, 75, 92, 83, 126, 110, 70, 132), (left,) + (right,)*7, stretch_last=False)
        self.summary.setEmptyHint("添加交易员，使用相同本金进行比较")
        self.summary.setFixedHeight(168)
        self.summary.currentCellChanged.connect(self.details)
        header = self.summary.horizontalHeader()
        header.setSectionsClickable(True)
        header.setCursor(Qt.PointingHandCursor)
        header.sectionClicked.connect(self.sort_view)
        self.search.textChanged.connect(self.refresh_view)
        body.addWidget(self.summary)
        tabs = QHBoxLayout()
        self.tabs = Segments([("模拟成交", 0), ("模拟持仓", 1), ("七日归因", 2), ("收益曲线", 3)], compact=True)
        self.tabs.setProperty("paperTabs", True)
        self.tabs.setMinimumWidth(316)
        self.tabs.currentIndexChanged.connect(self.details)
        tabs.addWidget(self.tabs)
        tabs.addStretch()
        self.organize = QPushButton("管理名单")
        self.organize.clicked.connect(self.organize_list)
        tabs.addWidget(self.organize)
        self.report = QPushButton("复制七日周报")
        self.report.clicked.connect(self.copy_report)
        tabs.addWidget(self.report)
        body.addLayout(tabs)
        self.detail_note = label("", "caption")
        self.detail_note.setWordWrap(True)
        self.detail_note.setTextFormat(Qt.PlainText)
        self.detail_note.setProperty("keepNativeLanguage", True)
        detail_row = QHBoxLayout()
        detail_row.addWidget(self.detail_note, 1)
        self.analysis = QPushButton("分析与分享")
        self.analysis.clicked.connect(self.show_insights)
        detail_row.addWidget(self.analysis)
        self.export = QPushButton("导出 CSV")
        self.export.setObjectName("textAction")
        self.export.setToolTip("导出选中交易员的全部模拟成交，包含时间和金额，不含昵称与 ID。")
        self.export.clicked.connect(self.export_selected)
        detail_row.addWidget(self.export)
        body.addLayout(detail_row)
        self.orders = app._table(("时间", "品种", "方向", "开/平", "数量", "成交均价", "已实现"),
                                 (122, 112, 72, 70, 112, 112, 100),
                                 (left, left, left, left, right, right, right), stretch_last=False)
        self.holdings = app._table(("品种", "方向", "数量", "开仓均价", "标记价", "浮动盈亏"),
                                   (120, 75, 106, 112, 106, 108),
                                   (left, left, right, right, right, right), stretch_last=False)
        self.attribution = app._table(
            ("品种", "方向", "平仓笔数", "盈利笔数", "盈利合计", "亏损合计", "已实现", "收益贡献"),
            (104, 68, 85, 78, 108, 108, 92, 110), (left, left) + (right,)*6, stretch_last=False)
        self.attribution.setEmptyHint("近七日暂无匹配的模拟平仓")
        self.attribution.horizontalHeaderItem(7).setToolTip("近七日该合约方向已实现盈亏 ÷ 初始虚拟本金。")
        for table in (self.orders, self.holdings, self.attribution):
            table.setMinimumHeight(125)
            body.addWidget(table, 1)
        self.curve_panel, plot = card(12)
        self.curve_title = label("", "section")
        self.curve_title.setProperty("keepNativeLanguage", True)
        self.curve_title.setWordWrap(True)
        plot.addWidget(self.curve_title)
        self.curve = EquityCurve(stepped=True, empty_hint="匹配到模拟平仓后显示余额变化。")
        self.curve.setProperty("keepNativeLanguage", True)
        self.curve.setMinimumHeight(126)
        plot.addWidget(self.curve, 1)
        plot.addWidget(label("按公开订单时间显示已实现余额，不含浮盈亏。悬停或按左右键查看。", "caption"))
        body.addWidget(self.curve_panel, 1)
        hint = label("数量按本金与首次获取的带单员权益等比换算。未计手续费、资金费、保证金限制或强平。"
                     "回撤仅按已实现盈亏计算。公开历史可能不完整，模拟结果不代表实盘。", "help")
        hint.setWordWrap(True)
        body.addWidget(hint)
        self.restore()
        self.render()

    def pick(self, index):
        if not self.app._net_allowed or self.app._offline:
            return
        from ui.lead_picker import LeadPicker
        picker = LeadPicker(self)
        i18n.set_text(picker.note, "仅填入模拟跟单名单，不会切换工作台的带单员。")
        if picker.exec() == QDialog.DialogCode.Accepted:
            self.inputs[index].setText(picker.selected_id)
        picker.deleteLater()

    def verify_star(self, parent):
        from ui.trial_access import VerifyStar
        if self.verified:
            return True
        if not self.app._net_allowed or self.app._offline:
            i18n.set_text(self.note, "当前离线，无法读取公开数据。")
            return False
        dialog = VerifyStar(parent)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        dialog.deleteLater()
        if not accepted:
            return False
        self.verified = True
        if self.extras and self.trials:
            self.cursor = 3
            i18n.set_text(self.note, "验证成功，已恢复完整名单。")
        self.render()
        return True

    def manage(self):
        from ui.trial_access import ExtraTraders
        if self.trials:
            existing = [trial.pid for trial in self.trials]
        else:
            try:
                existing = [binance_id(edit.text()) for edit in self.inputs if edit.text().strip()]
                if len(set(existing)) != len(existing) or EXAMPLE_PORTFOLIO_ID in existing:
                    raise ValueError
            except ValueError:
                i18n.set_text(self.note, "请输入不同的币安带单员链接或 ID。")
                return
        if not self.verified and len(existing) >= 3:
            if not self.verify_star(self) or self.extras:
                return
        dialog = ExtraTraders(self, existing, self.extras, bool(self.trials))
        if dialog.exec() == QDialog.DialogCode.Accepted:
            ids = existing + dialog.ids
            if len(ids) > 3 and not self.verified:
                dialog.deleteLater()
                return
            if self.trials:
                first = self.trials[0]
                updated = self.trials + [Trial(pid, first.capital, first.start, first.recent, gap=True)
                                         for pid in dialog.ids]
                if self.path is not None and not self.save(updated):
                    dialog.deleteLater()
                    return
                self.trials = updated
                if dialog.ids and not self.cursor:
                    self.cursor = len(existing) - len(existing) % 3
            self.extras = ids[3:]
            for index, edit in enumerate(self.inputs):
                edit.setText(ids[index] if index < len(ids) else "")
            i18n.set_text(self.note, "")
            self.render()
        dialog.deleteLater()

    def organize_list(self):
        from ui.trial_access import OrganizeTraders
        if self.running or len(self.trials) < 2:
            return
        dialog = OrganizeTraders(self)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        ids = dialog.ids
        dialog.deleteLater()
        if not accepted or self.running or not ids:
            return
        by_id = {t.pid: t for t in self.trials}
        if len(set(ids)) != len(ids) or not set(ids) <= by_id.keys():
            return
        updated = [by_id[pid] for pid in ids]
        if self.path is not None and not self.save(updated):
            return
        self.trials = updated
        self.extras = ids[3:]
        self.cursor = 0
        self.batch = ()
        self.errors = {k: v for k, v in self.errors.items() if k in ids}
        self.quotes = {k: v for k, v in self.quotes.items() if k in ids}
        for i, edit in enumerate(self.inputs):
            edit.setText(ids[i] if i < len(ids) else "")
        i18n.set_text(self.note, "")
        self.render()

    def restore(self):
        if not self.path:
            return
        try:
            raw = self.path.read_bytes()
        except FileNotFoundError:
            return
        except OSError:
            self.path = None
            self.save_error()
            return
        try:
            trials, skipped = decode_ledger(raw)
        except (ValueError, RecursionError):
            self.path = None
            self.save_error()
            return
        if skipped:
            # Quarantine until explicit confirmation. Never promote an extra
            # trader or persist a partial list automatically.
            self.recovery = self.path, fingerprint(raw), trials, skipped
            self.path = None
            self.recover_btn.show()
            self.save_error()
            return
        self.load_rows(trials)

    def load_rows(self, trials):
        self.trials = trials
        self.extras = [t.pid for t in trials[3:]]
        self.cursor = 0
        self.batch = ()
        self.errors.clear()
        self.quotes.clear()
        if trials:
            self.amount.setText(str(trials[0].capital))
            self.mode.setCurrentIndex(int(trials[0].recent))
            for i, edit in enumerate(self.inputs):
                edit.setText(trials[i].pid if i < len(trials) else "")

    def recover_ledger(self):
        if not self.recovery or self.running or self.trials:
            return
        path, digest, trials, skipped = self.recovery
        t = i18n.translate
        text = t("找到 {good} 位记录完整的交易员，另有 {bad} 条记录损坏。将原文件备份到同一目录，仅恢复完整记录。继续吗？")
        if QMessageBox.question(self, t("备份并恢复"), text.format(good=len(trials), bad=skipped),
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            backup = backup_original(path, digest)
            if not self.save(trials, destination=path, expected=digest):
                raise OSError
        except (ValueError, OSError):
            i18n.set_text(self.storage_warning, "恢复失败，原文件已变化或无法写入。请核对文件并重新启动。")
            return
        self.path = path
        self.recovery = None
        self.recover_btn.hide()
        self.load_rows(trials)
        i18n.set_text(self.note, "")
        self.render()
        self.app.statusBar().showMessage(t("模拟记录已恢复，原文件备份为") + " " + backup.name, 15000)

    def save_error(self):
        i18n.set_text(self.storage_warning, "部分记录损坏。可在开始前恢复，直接开始将仅在本次运行保留新记录。"
                      if self.recovery else "模拟跟单记录无法读写，新数据仅本次有效。")
        self.storage_warning.show()

    def save(self, trials=None, *, destination=None, expected=None):
        path = destination or self.path
        if path is None:
            return False
        records = self.trials if trials is None else trials
        target = QSaveFile(str(path))
        try:
            if not target.open(QIODevice.WriteOnly):
                raise OSError

            def write(part):
                if target.write(part) != len(part):
                    raise OSError

            write(b"[")
            for index, trial in enumerate(records):
                if index:
                    write(b",")
                write(trial.encoded())
            write(b"]")
            if expected is not None and fingerprint(path.read_bytes()) != expected:
                raise OSError
            if not target.commit():
                raise OSError
        except (OSError, TypeError, ValueError, OverflowError):
            if target.isOpen():
                target.cancelWriting()
            self.save_error()
            return False
        self.storage_warning.hide()
        return True

    def reset(self):
        t = i18n.translate
        if QMessageBox.question(self, t("重置模拟跟单"), t("清空本地模拟跟单记录并重新选择交易员？")) != QMessageBox.Yes:
            return
        if self.path is not None and not self.save([]):
            return
        self.stop()
        self.trials.clear()
        self.extras = []
        self.cursor = 0
        self.quotes.clear()
        self.errors.clear()
        i18n.set_text(self.note, "")
        self.render()

    def stop(self):
        if self.busy and self.batch:
            self.cursor = next((i for i, t in enumerate(self.trials) if t.pid == self.batch[0]), 0)
        self.running = False
        self.epoch += 1
        self.timer.stop()

    def toggle(self):
        if self.running:
            self.stop()
            self.render()
            return
        if not self.app._net_allowed or self.app._offline:
            i18n.set_text(self.note, "当前离线，无法读取公开数据。")
            return
        if not self.trials:
            try:
                capital = float(self.amount.text().strip())
                if not math.isfinite(capital) or not 1 <= capital <= 1e9:
                    raise ValueError
            except ValueError:
                i18n.set_text(self.note, "请输入 1 至 10 亿之间的模拟本金。")
                return
            try:
                ids = [binance_id(e.text()) for e in self.inputs if e.text().strip()]
                if self.verified:
                    ids.extend(self.extras)
                if not ids or len(set(ids)) != len(ids) or EXAMPLE_PORTFOLIO_ID in ids:
                    raise ValueError
            except ValueError:
                i18n.set_text(self.note, "请输入不同的币安带单员链接或 ID。")
                return
            self.extras = ids[3:]
            start = time.time()
            self.trials = [Trial(pid, capital, start, self.mode.currentData()) for pid in ids]
            for index, edit in enumerate(self.inputs):
                edit.setText(ids[index] if index < len(ids) else "")
        self.running = True
        i18n.set_text(self.note, "")
        self.save()
        self.render()
        self.poll()

    def poll(self):
        if not self.running or self.busy:
            return
        if not self.app._net_allowed or self.app._offline:
            self.stop()
            self.controls()
            i18n.set_text(self.note, "当前离线，无法读取公开数据。")
            return
        self.busy = True
        epoch = self.epoch
        allowed = self.trials if self.verified else self.trials[:3]
        start = self.cursor if self.cursor < len(allowed) else 0
        rows = allowed[start:start+3]
        ids = tuple(row.pid for row in rows)
        established = frozenset(row.pid for row in rows if row.basis)
        self.batch = ids
        self.cursor = (start + len(ids)) % len(allowed)
        self.controls()

        def worker():
            try:
                data, marks = snapshot(ids, established)
            except Exception:
                data, marks = {}, {}
            try:
                self.loaded.emit(epoch, data, marks)
            except RuntimeError:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def finish(self, epoch, data, marks):
        self.busy = False
        if epoch != self.epoch or not self.running:
            self.controls()
            if self.running:
                self.poll()
            return
        now = time.time()
        for trial in self.trials:
            if trial.pid not in self.batch:
                continue
            self.errors.pop(trial.pid, None)
            try:
                trial.update(*data[trial.pid], now)
                # Refresh quantities and prices together, only for this trader's batch.
                self.quotes[trial.pid] = {f.symbol: marks[f.symbol] for f in trial.history.values()
                                          if f.symbol in marks}
            except OverflowError:
                self.errors[trial.pid] = "已达模拟跟单记录上限"
            except (KeyError, ValueError, TypeError, OSError):
                self.errors[trial.pid] = "同步失败"
        self.save()
        self.render(changed=self.batch)
        active = self.trials if self.verified else self.trials[:3]
        if all(self.errors.get(t.pid) == "已达模拟跟单记录上限" for t in active):
            self.stop()
            self.controls()
        else:
            self.timer.start(60000)

    def controls(self):
        comparing = len(self.trials) > 1
        self.comparison.setVisible(comparing)
        for control in [*self.inputs, *self.pickers]:
            control.setVisible(not comparing)
        for control in [*self.inputs, *self.pickers, self.mode, self.amount]:
            control.setEnabled(not self.trials)
        self.recover_btn.setEnabled(not self.trials and not self.running)
        self.clear_btn.setEnabled(bool(self.trials))
        self.report.setEnabled(any(t.last for t in self.trials))
        self.organize.setVisible(len(self.trials) > 1)
        self.organize.setEnabled(not self.running)
        self.organize.setToolTip(i18n.translate("暂停后可调整同步顺序或移除单个交易员。"))
        more = ("更多交易员" if self.verified else "验证 GitHub Star" if self.extras else "添加更多")
        self.more.setIcon(icon("verified", self.app.theme.tokens()["INK"]) if self.verified else QIcon())
        self.more.setText(i18n.translate(more) + (f"  +{len(self.extras)}" if self.extras else ""))
        self.more.setToolTip(i18n.translate("人数不限 · 本次启动已验证" if self.verified else "前三位无需登录，添加更多需验证 GitHub Star。"))
        i18n.set_text(self.start_btn, "暂停模拟跟单" if self.running else "继续模拟跟单" if self.trials else "开始模拟跟单")
        t = i18n.translate
        if not self.running:
            status = t("模拟跟单已暂停" if self.trials else "仅模拟")
        elif self.extras and self.verified:
            total = (len(self.trials) + 2) // 3
            if self.busy and self.batch:
                first = next((i for i, tr in enumerate(self.trials) if tr.pid == self.batch[0]), 0)
                status = t("同步中 · 第 {part}/{total} 批").format(part=first//3 + 1, total=total)
            else:
                status = t("下一批 · {part}/{total}").format(part=self.cursor//3 + 1, total=total)
        elif self.extras:
            status = t("仅同步前 3 位")
        else:
            status = t("同步模拟跟单中" if self.busy else "每分钟同步")
        self.status.setText(status)
        if not self.note.text():
            i18n.set_text(self.note, "公开订单可能延迟或缺失，暂停期间的记录可能在恢复后补入。" if self.trials
                          else "添加交易员，使用相同本金进行比较")

    def fill_table(self, table, rows):
        table.setRowCount(len(rows))
        for i, cells in enumerate(rows):
            for j, text in enumerate(cells):
                item = self.app._mk_item(text, table._aligns[j], tip=text)
                item.setData(Qt.UserRole + 102, True)
                table.setItem(i, j, item)

    def render(self, *, changed=None):
        self.controls()
        # Only a completed batch may reuse prior results. List, language and
        # verification changes always rebuild the view, including locked rows.
        partial = changed is not None and len(self.results) == len(self.trials)
        previous = self.results
        self.results = []
        for index, trial in enumerate(self.trials):
            if partial and trial.pid not in changed:
                self.results.append(previous[index])
                continue
            current = (index < 3 or self.verified) and trial.pid not in self.errors
            self.results.append(trial.replay(self.quotes.get(trial.pid, {}) if current else {}))
        if len(self.trials) < 2:
            self.clear_view()
        else:
            self.refresh_view()

    def sort_view(self, column):
        if len(self.trials) < 2:
            return
        self.descending = not self.descending if self.sort_column == column else column not in (0, 5)
        self.sort_column = column
        self.refresh_view()
        self.summary.scrollToTop()

    def clear_view(self):
        self.sort_column = None
        with QSignalBlocker(self.search):
            self.search.clear()
        self.refresh_view()

    def current_index(self):
        row = self.summary.currentRow()
        return self.view_indices[row] if 0 <= row < len(self.view_indices) else -1

    def refresh_view(self, *_):
        # Presentation order must never change quota, polling, or report order.
        table = self.summary
        item = table.item(table.currentRow(), 0)
        selected = item.data(Qt.UserRole + 103) if item else None
        query = self.search.text().strip().casefold()
        column = self.sort_column
        ranked, missing = [], []
        for i, (t, r) in enumerate(zip(self.trials, self.results)):
            if query and query not in t.pid and query not in t.name.casefold():
                continue
            locked = i >= 3 and not self.verified
            current = t.last and not locked and t.pid not in self.errors
            total = r.total if current else None
            rate = total / t.capital if total is not None else None
            realized = r.realized if t.last else None
            floating = r.floating if current else None
            drawdown = r.drawdown if t.last else None
            key = (t.name.casefold() or t.pid, rate, total, realized, floating, drawdown,
                   len(r.trades) if t.last else None, t.last if current else None)
            cells = (t.name or t.pid, f"{rate:+.2%}" if rate is not None else "—", money(total),
                     money(realized), money(floating), f"{drawdown:.2%}" if t.last else "—",
                     str(len(r.trades)), i18n.translate("待验证") if locked else
                     i18n.translate(self.errors[t.pid]) if t.pid in self.errors else local(t.last))
            group = missing if column is not None and key[column] is None else ranked
            group.append((i, key, cells))
        header = table.horizontalHeader()
        header.setSortIndicatorShown(column is not None)
        if column is not None:
            ranked.sort(key=lambda x: x[1][column], reverse=self.descending)
            header.setSortIndicator(column, Qt.DescendingOrder if self.descending else Qt.AscendingOrder)
        rows = ranked + missing
        self.view_indices = [row[0] for row in rows]
        self.visible_count.setText(f"{len(rows)} / {len(self.trials)}")
        self.reset_view.setEnabled(bool(query) or column is not None)
        table.setEmptyHint("没有匹配的交易员" if query else "添加交易员，使用相同本金进行比较")
        with QSignalBlocker(table):
            self.fill_table(table, [row[2] for row in rows])
            focus = 0
            for row, (i, _, cells) in enumerate(rows):
                pid = self.trials[i].pid
                table.item(row, 0).setData(Qt.UserRole + 103, pid)
                table.item(row, 0).setToolTip(f"{cells[0]}  ·  {pid}" if cells[0] != pid else pid)
                if pid == selected:
                    focus = row
                for col in (1, 2, 3, 4):
                    if cells[col].startswith(("+", "-")) and cells[col][1:] not in ("0.00", "0.00%"):
                        role = "POS" if cells[col].startswith("+") else "NEG"
                        table.item(row, col).setForeground(QColor(self.app.theme.tokens()[role]))
            if rows:
                table.setCurrentCell(focus, 0)
        self.details()

    def details(self, *_):
        t = i18n.translate
        index = self.current_index()
        self.analysis.setEnabled(0 <= index < len(self.results) and bool(self.results[index].trades))
        self.export.setEnabled(0 <= index < len(self.results) and bool(self.results[index].trades))
        orders = self.tabs.currentIndex() == 0
        self.orders.setVisible(orders)
        self.holdings.setVisible(self.tabs.currentIndex() == 1)
        self.attribution.setVisible(self.tabs.currentIndex() == 2)
        self.curve_panel.setVisible(self.tabs.currentIndex() == 3)
        if not 0 <= index < len(self.results):
            self.detail_note.clear()
            self.orders.setRowCount(0)
            self.holdings.setRowCount(0)
            self.attribution.setRowCount(0)
            self.curve_title.clear()
            self.curve.set_data([])
            return
        trial, r = self.trials[index], self.results[index]
        first = min(trial.history)[0] if trial.history else None
        parts = [trial.name or trial.pid, f"{t('首次订单')} {local(first)}",
                 f"{t('最近同步')} {local(trial.last)}", f"{t('未匹配平仓')} {r.unmatched}"]
        if index >= 3 and not self.verified:
            parts.append(t("待验证"))
        elif trial.pid in self.errors:
            parts.append(t(self.errors[trial.pid]))
        if trial.gap:
            parts.append(t("记录可能有缺口"))
        self.detail_note.setText("   ·   ".join(parts))
        if orders:
            self.fill_table(self.orders, [
                (local(x.time), x.symbol, t("多" if x.side == "LONG" else "空"),
                 t("开仓" if x.action == "OPEN" else "平仓"), f"{x.quantity:.9g}",
                 f"{x.price:.10g}", money(x.pnl)) for x in reversed(r.trades[-500:])])
        elif self.tabs.currentIndex() == 1:
            self.fill_table(self.holdings, [
                (sym, t("多" if side == "LONG" else "空"), f"{qty:.9g}", f"{entry:.10g}",
                 "—" if mark is None else f"{mark:.10g}", money(pnl))
                for sym, side, qty, entry, mark, pnl in r.positions])

        elif self.tabs.currentIndex() == 2:
            groups = weekly_attribution(r.trades, time.time())
            self.fill_table(self.attribution, [
                (g.symbol, t("多" if g.side == "LONG" else "空"), str(g.closes), str(g.wins),
                 money(g.profit), money(g.loss), money(g.realized), f"{g.realized/trial.capital:+.2%}")
                for g in groups])

        else:
            points = r.balance_points(trial)
            exits = [x.pnl for x in r.trades if x.pnl is not None]
            win_rate = f"{sum(pnl > 0 for pnl in exits)/len(exits):.1%}" if exits else "—"
            self.curve_title.setText(
                f"{t('已实现余额')}  {trial.capital+r.realized:,.2f} USDT     "
                f"{t('已实现收益率')}  {r.realized/trial.capital:+.2%}     "
                f"{t('平仓胜率')}  {win_rate}" if trial.last else "")
            self.curve.setAccessibleName(t("模拟跟单已实现余额，单位 USDT"))
            self.curve.setAccessibleDescription(self.curve_title.text())
            self.curve.set_data(points)

    def show_insights(self):
        from ui.paper_insights import PaperInsights
        index = self.current_index()
        if 0 <= index < len(self.results) and self.results[index].trades:
            dialog = PaperInsights(self, index)
            dialog.exec()
            dialog.deleteLater()

    def export_selected(self):
        from ui.review_export import paper_csv, save_csv
        index = self.current_index()
        if 0 <= index < len(self.results) and self.results[index].trades:
            data = paper_csv(self.results[index].trades, self.trials[index].capital)
            save_csv(self, data, "CopyDesk-Paper")

    def weekly(self):
        t = i18n.translate
        now = time.time()
        cutoff = now - 7*86400
        lines = [t("CopyDesk · 近七日零滑点模拟跟单"), f"{local(cutoff)} — {local(now)}"]
        for i, (trial, result) in enumerate(zip(self.trials, self.results), 1):
            trades = [x for x in result.trades if cutoff <= x.time <= now]
            groups = weekly_attribution(trades, now)
            pnl = sum(g.realized for g in groups)
            lines.append(f"\n{t('交易员')} {i}  ·  {t('最近同步')} {local(trial.last)}")
            if trades:
                lines.append(f"{t('首次订单')} {local(trades[0].time)}  ·  {t('模拟笔数')} {len(trades)}"
                             f"  ·  {t('已实现收益率')} {pnl/trial.capital:+.2%}")
            else:
                lines.append(t("暂无模拟成交"))
            if groups:
                lines.append(f"{t('平仓笔数')} {sum(g.closes for g in groups)}  ·  "
                             f"{t('盈利笔数')} {sum(g.wins for g in groups)}")
            if trial.gap or result.unmatched or trial.pid in self.errors:
                lines.append(t("记录可能有缺口"))
        lines.append("\n" + t("仅统计已观察的模拟成交，未计费用、资金费及浮盈亏。"))
        return "\n".join(lines)

    def copy_report(self):
        QApplication.clipboard().setText(self.weekly())
        self.app.statusBar().showMessage(i18n.translate("已复制周报，隐藏了交易员身份与金额。"), 4500)
