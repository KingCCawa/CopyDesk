"""Interaction regressions for the isolated Qt self-test."""
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6.QtCore import QPointF
import i18n


def verify_markets(ui, app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    page = ui.okx_page
    assert not ui.brand_mark.pixmap().isNull()
    assert ui.brand_mark.pixmap().toImage() == ui.windowIcon().pixmap(
        ui.brand_mark.size(), ui.devicePixelRatioF()).toImage()
    assert ui.binance_button.isChecked() and not ui.okx_button.isChecked()
    ui.lead_caption.click()
    assert ui.nb.currentIndex() == 6 and ui.settings_pages.currentIndex() == 0
    draft = ui.edit_pid.text()
    ui.edit_pid.setText("9990001112223334447")
    initial_tone = ui.tone_box.currentIndex()
    with patch.object(page, "refresh") as okx_refresh, patch.object(ui, "force_refresh") as bn_refresh:
        for width, height in ((980, 600), (1366, 768), (1440, 900)):
            ui.resize(width, height)
            app.processEvents()
            for button in (ui.binance_button, ui.okx_button):
                center = button.mapTo(ui, button.rect().center())
                assert ui.childAt(center) is button
                assert ui._local_hit(center.x(), center.y()) == 1  # HTCLIENT
            QTest.mouseClick(ui.okx_button, Qt.LeftButton)
            QTest.mouseClick(ui.okx_button, Qt.LeftButton)
            app.processEvents()
            assert ui.okx_button.isChecked() and not ui.binance_button.isChecked()
            assert page.isVisible() and page.window() is ui and not ui.binance_page.isVisible()
            assert not ui.terminal.bar.isVisible() and not ui.parameter_panel.isVisible()
            assert page.navigation.width() == (66 if width < 1260 else 164)
            assert ui.tone_box.isVisible() and ui.width() == width
            for index in (0, 2, 3, 4, 5, 1):
                page.navigation.items[index].click()
                app.processEvents()
                assert page.pages.currentIndex() == index
                assert page.heading.text() == page.pages.tabText(index)
            page.code.setText("aB12345678901234")
            ui.tone_box.setCurrentIndex(3)
            QTest.mouseClick(ui.binance_button, Qt.LeftButton)
            QTest.mouseClick(ui.binance_button, Qt.LeftButton)
            app.processEvents()
            assert ui.binance_button.isChecked() and not ui.okx_button.isChecked()
            assert ui.nb.currentIndex() == 6 and ui.edit_pid.text() == "9990001112223334447"
            assert ui.terminal.bar.isVisible() and not page.isVisible()
        okx_refresh.assert_not_called()
        bn_refresh.assert_not_called()
        if ui.testAttribute(Qt.WA_DontShowOnScreen):
            app.setActiveWindow(ui)
        else:
            ui.activateWindow()
        app.processEvents()
        QTest.keyClick(ui, Qt.Key_8, Qt.ControlModifier)
        app.processEvents()
        assert page.isVisible() and page.pages.currentIndex() == 1
        assert page.code.text() == "aB12345678901234"
        QTest.keyClick(ui, Qt.Key_F5)
        okx_refresh.assert_called_once_with()
        bn_refresh.assert_not_called()
        page.code.clear()
        page.pages.setCurrentIndex(0)
        QTest.keyClick(ui, Qt.Key_2, Qt.ControlModifier)
        app.processEvents()
        assert ui.nb.currentIndex() == 1 and ui.tone_box.isVisible()
        assert ui.tone_box.currentIndex() == 3
        QTest.keyClick(ui, Qt.Key_F5)
        bn_refresh.assert_called_once_with()
    ui.tone_box.setCurrentIndex(initial_tone)
    ui.edit_pid.setText(draft)
    ui.nb.setCurrentIndex(0)


def verify_language(ui, app):
    import json
    import sys
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    module = sys.modules[type(ui).__module__]
    draft = ui.edit_pid.text()
    mode = ui.mode_box.currentData(), ui.okx_page.mode.currentData()
    with TemporaryDirectory() as folder:
        path = Path(folder) / "gui-config.json"
        before = {"language": "zh", "portfolio_id": "1111111111111111", "keep": 7, "copy_multiplier": 0.3}
        path.write_text(json.dumps(before), encoding="utf8")
        with patch.object(module, "CONFIG_FILE", path), patch.object(ui, "_config_writable", True):
            ui.resize(980, 600)
            ui.edit_pid.setText("2222222222222222")
            ui.okx_button.click()
            app.processEvents()
            QTest.mouseClick(ui.language_btn, Qt.LeftButton)
            app.processEvents()
            assert ui.okx_button.isChecked() and ui.lang_box.currentData() == "en"
            assert ui.okx_page.heading.text() == "Open Positions"
            assert ui.lang_box.itemText(0) == "Chinese"
            assert ui.announce_text.placeholderText().startswith("Start monitoring")
            assert ui.tree_fills.horizontalHeaderItem(8).text() == "Held now U"
            assert ui.tree_fills.horizontalHeaderItem(8).toolTip().startswith("Current position")
            assert ui.tree_quality.horizontalHeaderItem(5).text() == "Filled qty"
            assert ui.language_btn.text() == "ZH" and ui.navigation.items[6].text() == "Settings"
            assert ui.navigation.items[0].caption() == "Copy P&L"
            assert json.loads(path.read_text()) == dict(before, language="en")
            assert ui.edit_pid.text() == "2222222222222222"
            assert ui._load_config()["language"] == "en"
            assert ui._load_config()["copy_multiplier"] == 0.3
            ui.binance_button.click()
            ui._binance_tab(6)
            ui.settings_pages.setCurrentIndex(3)
            ui.lang_box.setCurrentIndex(ui.lang_box.findData("zh"))
            ui.lang_box.activated.emit(ui.lang_box.currentIndex())
            app.processEvents()
            assert ui.tree_fills.horizontalHeaderItem(8).text() == "当前持仓 U"
            assert ui.announce_text.placeholderText().startswith("开始监控")
            assert ui.language_btn.text() == "EN" and ui.navigation.items[6].text() == "运行配置"
            assert json.loads(path.read_text()) == before
            assert mode == (ui.mode_box.currentData(), ui.okx_page.mode.currentData())
            ui.edit_pid.setText(draft)
            ui.settings_pages.setCurrentIndex(0)
            ui.nb.setCurrentIndex(0)


def verify_help(ui, app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from ui.guide import system_info

    ui.activateWindow()
    app.processEvents()
    QTest.keyClick(ui, Qt.Key_F1)
    app.processEvents()
    guide = ui.guide
    assert guide and guide.isVisible() and not guide.isModal()
    assert guide.tabs.currentIndex() == 0 and not guide.preview.image.isNull()
    guide.zoom.click()
    assert guide.preview.minimumWidth() == guide.preview.image.width()
    guide.tabs.setCurrentIndex(1)
    assert not guide.zoom.isChecked() and not guide.preview.image.isNull()
    assert ui.binance_button.isChecked()
    with patch("ui.guide.QDesktopServices.openUrl", return_value=True) as opening:
        guide.star.click()
        assert opening.call_args.args[0].toString() == "https://github.com/KingCCawa/CopyDesk"
        guide.releases.click()
        assert opening.call_args.args[0].toString() == "https://github.com/KingCCawa/CopyDesk/releases/latest"
        guide.folder_btn.click()
        assert opening.call_args.args[0].isLocalFile()
    assert len(system_info().splitlines()) == 4 and "CopyDesk" in system_info()
    guide.close_btn.click()
    assert not guide.isVisible()
    ui.okx_button.click()
    ui.help_btn.click()
    app.processEvents()
    from core.guide_assets import OKX_STEMS, PAGES
    assert ui.guide is guide and guide.isVisible()
    assert guide.tabs.count() == len(PAGES)
    guide.tabs.setCurrentIndex(next(i for i, item in enumerate(PAGES) if item[0] == "star-workspace"))
    assert not guide.preview.image.isNull()
    guide.close()
    for index, stem in enumerate(OKX_STEMS):
        ui.okx_page.pages.setCurrentIndex(index)
        ui.help_btn.click()
        app.processEvents()
        assert PAGES[guide.tabs.currentIndex()][0] == stem and not guide.preview.image.isNull()
        assert not ui.okx_page.busy
        guide.close()
    ui.okx_page.pages.setCurrentIndex(0)
    ui.binance_button.click()
    ui.activateWindow()
    app.processEvents()


def verify_welcome_and_navigation(ui, app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from ui.welcome import Welcome
    from ui.jump import Jump

    original = i18n.get_language()
    with patch("ui.welcome.QDesktopServices.openUrl", return_value=False) as browser:
        welcome = Welcome(ui)
        welcome.open()
        app.processEvents()
        assert app.activeModalWidget() is welcome and welcome.enter.isDefault()
        QTest.keyClick(welcome, Qt.Key_Escape)
        assert not welcome.isVisible() and welcome.shade is None
        welcome.open()
        import json
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory
        module = sys.modules[type(ui).__module__]
        with TemporaryDirectory() as folder:
            path = Path(folder) / "gui-config.json"
            with patch.object(module, "CONFIG_FILE", path), patch.object(module, "ENV_FILE", Path(folder) / ".env"), \
                    patch.object(ui, "_config_writable", True):
                assert module.ensure_local_files()
                profile = json.loads(path.read_text(encoding="utf-8"))
                assert profile["language"] == welcome.language.currentData() == original == "zh"
                assert welcome.language_title.text() == "工作台语言"
                zh, en = (welcome.language._group.button(i) for i in range(2))
                assert (zh.text(), en.text()) == ("简体中文", "English")
                before_width = welcome.language.width()
                QTest.mouseClick(en, Qt.LeftButton)
                assert welcome.language.width() == before_width
                assert welcome.language.currentData() == i18n.get_language() == "en"
                assert welcome.language_title.text() == "Workspace language"
                assert welcome.enter.text() == "Open workspace"
                assert ui.lang_box.currentData() == "en" and ui.nb.tabText(2) == "Trade Events"
                assert (zh.text(), en.text()) == ("简体中文", "English")
                QTest.keyClick(welcome.enter, Qt.Key_Return)
                assert not welcome.isVisible()
                assert json.loads(path.read_text(encoding="utf-8")) == dict(profile, language="en")
                assert not module.ensure_local_files() and ui._load_config()["language"] == "en"
                welcome.open()
                with patch.object(Path, "replace", side_effect=OSError), \
                        patch.object(module.QMessageBox, "warning") as warning:
                    zh.click()
                    warning.assert_called_once()
                    assert welcome.language.currentData() == ui.lang_box.currentData() == "en"
                zh.click()
                assert welcome.language.currentData() == ui.lang_box.currentData() == "zh"
                QTest.keyClick(welcome, Qt.Key_Escape)
                assert ui._load_config()["language"] == "zh" and not welcome.isVisible()
        browser.assert_not_called()
        welcome.open()
        welcome.star.click()
        assert welcome.isVisible() and welcome.fallback.isVisible()
        assert welcome.fallback.text() == "https://github.com/KingCCawa/CopyDesk"
        browser.return_value = True
        welcome.star.click()
        assert not welcome.isVisible() and browser.call_count == 2
        assert all(c.args[0].toString() == welcome.fallback.text() for c in browser.call_args_list)
        welcome.deleteLater()
    with patch.object(ui, "force_refresh") as refresh, patch.object(ui.okx_page, "refresh") as okx_refresh:
        ui.activateWindow()
        app.processEvents()
        before = ui.nb.currentIndex()
        QTest.keyClick(ui, Qt.Key_K, Qt.ControlModifier)
        app.processEvents()
        jump = app.activeModalWidget()
        assert isinstance(jump, Jump)
        jump.search.setText("zzzz-no-route")
        QTest.keyClick(jump.search, Qt.Key_Return)
        assert jump.isVisible() and not jump.results.count()
        assert ui.nb.currentIndex() == before
        jump.search.setText("okx")
        assert jump.results.count() == ui.okx_page.pages.count()
        QTest.keyClick(jump.search, Qt.Key_Down)
        assert jump.results.currentRow() == 1
        QTest.keyClick(jump.search, Qt.Key_Return)
        assert ui.okx_button.isChecked() and ui.okx_page.pages.currentIndex() == 1
        ui.jump_btn.click()
        jump = app.activeModalWidget()
        jump.search.setText("copy quality")
        QTest.keyClick(jump.search, Qt.Key_Return)
        assert ui.binance_button.isChecked() and ui.review_tabs.currentIndex() == 1
        ui.review_tabs.setCurrentIndex(0)
        ui.jump_btn.click()
        jump = app.activeModalWidget()
        jump.search.setText("风控限制")
        QTest.keyClick(jump.search, Qt.Key_Return)
        assert ui.nb.currentIndex() == 6 and ui.settings_pages.currentIndex() == 2
        ui.settings_pages.setCurrentIndex(0)
        ui.okx_page.pages.setCurrentIndex(0)
        ui._binance_tab(before)
        refresh.assert_not_called()
        okx_refresh.assert_not_called()
        assert not ui.following
    app.processEvents()


def verify_entry_review(ui, app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLabel, QPushButton
    from core.review import EntryReview
    from ui.execution_review import ReviewDialog, duration
    from dataclasses import replace

    previous = ui.nb.currentIndex()
    language = i18n.get_language()
    ui.jump_btn.click()
    jump = app.activeModalWidget()
    jump.search.setText("missed entries")
    QTest.keyClick(jump.search, Qt.Key_Return)
    assert ui.review_tabs.currentIndex() == 2
    r = EntryReview("1", "BTCUSDT", "LONG", 100, "部分成交", 1800000001,
                    order_id="234", requested=1, quantity=.6, executed=.3, seen_at=1800000000,
                    sent=1800000000.25, returned=1800000000.50, terminal="入场超时撤单",
                    constraints=("单品种上限",))
    other = EntryReview("2", "ETHUSDT", "SHORT", 99, "回执待核实", 1800000001)
    pending = replace(r, key="3", status="已提交", quantity=1, executed=None)
    ui._update_reviews(dict(reviews={x.key: x for x in (r, other, pending)}))
    panel = ui.issues
    assert panel.table.rowCount() == 2
    for tab, table in ((1, ui.tree_quality), (2, panel.table)):
        ui.review_tabs.setCurrentIndex(tab)
        ui._update_reviews(dict(reviews={r.key: r}))
        table.setCurrentCell(0, 1)
        ui._update_reviews(dict(reviews={x.key: x for x in (r, other, pending)}))
        assert table.currentItem().text() == "BTCUSDT"
    assert len(ui.quality_export.rows) == 3
    assert panel.filters.button(0).text().startswith("2")
    assert panel.filters.button(3).text().startswith("0")
    panel.filters.button(5).click()
    assert panel.rows == [r] and ui.chart_btn.isEnabled()
    ui.trade_search.setText("eth")
    assert not panel.rows and not ui.chart_btn.isEnabled()
    ui.trade_search.setText("btc")
    ui._apply_language("en")
    app.processEvents()
    ui._show_guide()
    assert ui.guide.tabs.tabText(ui.guide.tabs.currentIndex()) == "Entry gaps"
    assert not ui.guide.preview.image.isNull()
    ui.guide.close()
    assert panel.table.item(0, 4).text() == "Symbol cap"
    assert panel.table.horizontalHeaderItem(5).text() == "Qty needed"
    import csv
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from ui.review_export import review_csv
    assert panel.export.text() == "Export CSV"
    with TemporaryDirectory() as folder:
        path = Path(folder) / "test.csv"
        def choose(*args):
            ui.trade_search.setText("eth")
            return str(path), "CSV (*.csv)"
        with patch("ui.review_export.QFileDialog.getSaveFileName", side_effect=choose):
            panel.export.click()
        assert not panel.export.isEnabled()
        record, = csv.DictReader(path.read_text(encoding="utf-8-sig").splitlines())
        assert record["Symbol"] == "BTCUSDT" and record["Primary reason"] == "Symbol cap"
        assert record["Filled qty"] == "0.3"
        ui.trade_search.setText("btc")
    data = review_csv([replace(other, symbol="=1+1", client_id="secret-id")]).decode("utf-8-sig")
    assert "secret-id" not in data and "'=1+1" in data
    assert next(csv.DictReader(data.splitlines()))["Filled qty"] == ""
    with patch.object(ui, "_view_symbol") as chart:
        ui.chart_btn.click()
        chart.assert_called_once_with("BTCUSDT")
    panel.table.setCurrentCell(0, 1)
    QTest.keyClick(panel.table, Qt.Key_Return)
    app.processEvents()
    dialog = app.activeModalWidget()
    assert isinstance(dialog, ReviewDialog)
    texts = [w.text() for w in dialog.findChildren(QLabel)]
    assert not any("一" <= c <= "龥" for c in "".join(texts))
    assert "Execution timeline" in texts and any("250 ms" in s for s in texts)
    assert dialog.findChild(QPushButton).text() == "Close"
    QTest.keyClick(dialog, Qt.Key_Escape)
    assert not dialog.isVisible()
    assert duration(15, 14) == duration(None, 14) == "—"
    ui._apply_language("zh")
    assert panel.table.item(0, 4).text() == "单品种上限"
    ui._update_reviews(dict(generation=457))
    assert panel.filters.checkedId() == 0 and not panel.rows and not ui.trade_search.text()
    ui.review_tabs.setCurrentIndex(0)
    ui._binance_tab(previous)
    ui._apply_language(language)
    app.processEvents()


def verify_public_mode(ui, app):
    import json
    import sys
    import time
    from tempfile import TemporaryDirectory
    from pathlib import Path
    from core.timing import SignalClock
    from copy_engine import _fill

    module = sys.modules[type(ui).__module__]
    with TemporaryDirectory() as d, patch.object(module, "CONFIG_FILE", Path(d) / "profile.json"):
        with patch.object(ui, "_has_credentials", return_value=True):
            for bad in (None, [], {"theme": []}, {"mode": "live", "improve_pct": None},
                        {"log_max_rows": 1e100}, {"poll_interval_s": 1e100}, {"leverage": "inf"}):
                original = json.dumps(bad).encode()
                module.CONFIG_FILE.write_bytes(original)
                cfg = ui._load_config()
                assert ui._profile_recovered and cfg["mode"] == "watch" and not cfg["auto_poll"]
                assert module.CONFIG_FILE.read_bytes() == original
            pid = "12345678912345"
            module.CONFIG_FILE.write_text(json.dumps(dict(portfolio_id=int(pid))), encoding="utf-8-sig")
            assert ui._load_config()["portfolio_id"] == pid and not ui._profile_recovered
            module.CONFIG_FILE.unlink()
            from types import SimpleNamespace
            from copy_engine import _make, PendingOrder
            from state_store import StateStore
            store = StateStore(Path(d) / "ledger.db")
            try:
                store.set_many({"lead_portfolio_id": pid, "filled_json": '{"ETHUSDT|LONG": 2}'})
                store.upsert_pending(PendingOrder("BTCUSDT", 1, "LONG", 1, 100, 2, 0, "synthetic"))
                profile = SimpleNamespace(cfg=ui._load_config(), store=store)
                module.App._recover_ledger_owner(profile)
                assert profile._profile_recovered and not profile.cfg["auto_poll"]
                assert profile.cfg["mode"] == "watch" and profile.cfg["portfolio_id"] == pid
                args = SimpleNamespace(autostart=True, no_auto_poll=False)
                assert not module.App._should_auto_monitor(profile, args)
                profile.cfg.update(portfolio_id="9999999999999999", mode="live", auto_poll=True)
                profile._profile_recovered = False
                assert module.App._should_auto_monitor(profile, args)
                module.App._recover_ledger_owner(profile)
                assert not module.App._should_auto_monitor(profile, args)
                assert profile.cfg["portfolio_id"] == pid and profile.cfg["mode"] == "watch"
                engine, _ = _make(False, store=store, portfolio_id=profile.cfg["portfolio_id"])
                assert store.get("lead_portfolio_id") == pid and len(store.load_pending()) == 1
                assert engine.filled_of("ETHUSDT", "LONG") == 2 and not module.CONFIG_FILE.exists()
                store.set("lead_portfolio_id", "invalid")
                try:
                    module.App._recover_ledger_owner(profile)
                except module.LedgerOwnerError:
                    assert len(store.load_pending()) == 1
                else:
                    raise AssertionError("Unknown ledger owner accepted")
            finally:
                store.close()
            for mode in ("dry-run", "bad-mode", "watch", "testnet", "live"):
                module.CONFIG_FILE.write_text(json.dumps(dict(mode=mode)))
                assert ui._load_config()["mode"] == (mode if mode in ("live", "testnet") else "watch")
            ui._on_mode_change()
            assert [ui.mode_box.itemData(i) for i in range(ui.mode_box.count())] == ["watch", "testnet", "live"]
        ui._on_mode_change()
    assert ui.mode_box.currentData() == "watch"
    assert ui.pnl_tabs.tabText(3) == "模拟跟单"
    from PySide6.QtWidgets import QMessageBox
    assert ui.archive_btn.isHidden()
    with patch.object(ui, "_has_old_simulation", return_value=True), \
            patch.object(ui, "_archive_old_simulation", return_value=True) as archive, \
            patch.object(QMessageBox, "question", return_value=QMessageBox.No) as confirm:
        ui._on_mode_change()
        assert not ui.archive_btn.isHidden()
        ui.archive_btn.click()
        archive.assert_not_called()
        ui._set_poll_button(True)
        assert not ui.archive_btn.isEnabled()
        ui._set_poll_button(False)
        confirm.return_value = QMessageBox.Yes
        ui.archive_btn.click()
        archive.assert_called_once()
        assert ui.archive_btn.isHidden()
    ui._set_poll_button(True)
    assert ui.follow_btn.isHidden() and not ui.mode_box.isEnabled()
    ui._set_poll_button(False)
    assert ui.mode_box.isEnabled()
    clock = SignalClock()
    cfg = ui._collect_config()
    assert cfg["mode"] == "watch" and not cfg["api_key"] and not cfg["api_secret"]
    assert not ui._account_matches()
    assert not ui._switch_broker("watch", cfg, ("watch", "", ""))
    assert not ui._apply_runtime(cfg)
    first = _fill("OPEN", "2026-12-21 01:00:00", 100, 10)
    latest = _fill("CLOSE", "2026-12-21 01:05:00", 102, 2)
    with patch.object(ui, "_apply_runtime", side_effect=AssertionError), \
            patch.object(ui.engine, "process", side_effect=AssertionError), \
            patch.object(ui.broker, "match_orders", side_effect=AssertionError), \
            patch.object(ui, "_record_pnl", side_effect=AssertionError):
        for batch, expected in (([first], []), ([first, latest], [latest.key]), ([first, latest], [])):
            meta = dict(balance=10000, timing=clock.observe(batch, time.time()))
            snap = ui._run_engine(batch, cfg, meta, marks={"BTCUSDT": 100})
            assert [s["key"] for s in snap["signals"]] == expected
            assert not snap["actions"] and snap["rows"][0][7:9] == ("—", "—")
    ui.runtime.configure(cfg)
    ui._render_snapshot(snap)
    assert ui._public_replay is snap["public_replay"]
    no_balance = ui._run_engine([first], cfg, dict(balance=0., balance_unavailable=True), marks={"BTCUSDT": 70})
    ui._render_snapshot(no_balance)
    assert ui.pnl_metrics["lead_bal"].text() == "—"
    assert ui.tree_lead_pos.item(0, 5).text() == "—"
    assert "余额暂不可用" in ui.status.text()
    ui._render_snapshot(snap)
    assert ui.tree_lead_pos.rowCount() == 1
    assert ui.pnl_metrics["net"].text() == "—"
    assert snap["public_replay"].totals[("BTCUSDT", "LONG")]["qty"] == 8
    ui._apply_language("en")
    assert ui.mode_box.currentText() == "Public monitor" and ui.pnl_tabs.tabText(3) == "Paper copy"
    with patch.object(ui, "_has_credentials", return_value=True):
        ui._on_mode_change()
        ui.mode_box.setCurrentIndex(ui.mode_box.findData("testnet"))
        assert not ui.runtime.config and not ui._snapshot_time and not ui._public_replay
        assert not ui.tree_fills.rowCount()
        ui.mode_box.setCurrentIndex(0)
    ui._on_mode_change()
    ui._apply_language("zh")
    verify_workspace_switch(ui, app)
    verify_trials(ui, app)


def verify_workspace_switch(ui, app):
    from tempfile import TemporaryDirectory
    from pathlib import Path
    from ui.jump import destinations
    from dataclasses import replace
    from copy_engine import _fill
    import time

    page = ui.trial_page
    background = ui.workspace.background
    paper, account = ui.workspace.paper, ui.workspace.account
    prior = ui.nb.currentIndex(), ui.pnl_tabs.currentIndex()
    with TemporaryDirectory() as folder, patch.object(page, "path", Path(folder)/"paper.json"), \
            patch.object(ui, "_has_credentials", return_value=True), patch.object(ui, "_offline", False), \
            patch.object(ui, "_net_allowed", True), patch.object(page, "poll") as poll, \
            patch.object(ui, "force_refresh") as refresh, patch.object(ui.engine, "resume_follow") as resume:
        ui._on_mode_change()
        ui._open_paper_copy()
        assert ui.views[account].isHidden() and not ui.pnl_tabs.isTabVisible(account)
        stale_route = next(open_page for _, _, _, words, open_page in destinations(ui)
                           if "paper copy trading" in words)
        page.inputs[0].setText("99887766554433221")
        page.mode.setCurrentIndex(1)
        page.toggle()
        assert page.running and poll.call_count == 1
        page.busy = True
        page.batch = (page.trials[0].pid,)
        page.timer.start(60000)
        epoch, ledger = page.epoch, page.path.read_bytes()
        for mode in ("live", "testnet"):
            ui.mode_box.setCurrentIndex(ui.mode_box.findData(mode))
            app.processEvents()
            assert page.running and page.timer.isActive() and page.epoch == epoch
            assert not ui.pnl_tabs.isTabVisible(paper) and ui.views[paper].isHidden()
            assert ui.paper_btn.isHidden() and not ui.paper_btn.isEnabled()
            assert ui.pnl_tabs.currentIndex() != paper and ui.views[account].isVisible()
            assert not any("paper copy trading" in row[3] for row in destinations(ui))
            ui.pnl_tabs.setCurrentIndex(paper)
            assert ui.pnl_tabs.currentIndex() == 0 and ui.views[0].isChecked()
            ui.views[account].click()
            stale_route()
            ui._open_paper_copy()
            assert ui.pnl_tabs.currentIndex() == account and page.running
            assert ui.workspace.read_status().orders is None
            assert poll.call_count == 1
            if mode == "live":
                from ui.live_poster import render_live
                from core.live_report import LiveSeries
                samples = LiveSeries()
                for t, net in [(1, 100), (2, 125), (3, 98)]:
                    samples.append(ui._live_scope(), {"mode": "live", "live_sample": (t, net)})
                report = samples.report(ui._live_scope())
                poster = render_live(report)
                assert (poster.width(), poster.height()) == (1200, 720)
                assert poster != render_live(report, example=True)
                with patch.object(ui, "live_series", samples), \
                        patch.object(ui, "_last_pnl", {"mode": "live"}), \
                        patch.object(ui, "_account_matches", return_value=True) as valid, \
                        patch("ui.live_poster.show_live_poster") as show:
                    ui._share_live()
                    assert show.call_args.args[1] == report
                    valid.return_value = False
                    ui._share_live()
                    assert show.call_args.args[1] is None
                with patch.object(ui.engine, "set_follow_enabled") as enable:
                    ui._set_follow(True, log=False)
                    enable.reset_mock()
                    live_state = ui._last_pnl, ui.runtime.config, ui.cfg["portfolio_id"]
                    stamp = int(time.time()) - 10
                    entry = replace(_fill("OPEN", "2026-11-05 12:00:01", 100, 10),
                                    order_ms=stamp * 1000)
                    fills = {page.batch[0]: ([entry], 10000, "Paper only")}
                    with patch.object(page.trials[0], "replay", wraps=page.trials[0].replay) as replay:
                        page.finish(epoch, fills, {"BTCUSDT": 105})
                        replay.assert_not_called()
                    assert ui.following and not page.errors and page.path.read_bytes() != ledger
                    assert live_state == (ui._last_pnl, ui.runtime.config, ui.cfg["portfolio_id"])
                    background.open.click()
                    app.processEvents()
                    assert page.isVisible() and page.orders.rowCount() == 1
                    assert not background.dialog.isModal() and ui.pnl_tabs.currentIndex() == account
                    background.dialog.close()
                    assert not page.isVisible() and page.running and page.timer.isActive()
                    enable.assert_not_called()
                    ui._set_follow(False, log=False)
        ledger = page.path.read_bytes()
        page.busy = True
        background.pause.click()
        page.finish(epoch, {}, {})
        assert not page.running and not page.timer.isActive() and not page.errors
        assert page.path.read_bytes() == ledger
        background.pause.click()
        assert page.running and poll.call_count == 2
        ui._apply_language("en")
        assert ui.views[account].text() == "Status"
        assert ui.workspace.status_page.summary[0].text() == "Testnet"
        assert ui.edit_sim_equity.text() == "—"
        with patch("ui.copy_status.QApplication.clipboard") as clipboard:
            ui.workspace.status_page.copy.click()
            text = clipboard.return_value.setText.call_args.args[0]
            assert "Testnet" in text and page.trials[0].pid not in text
        background.open.click()
        assert background.dialog.isVisible() and page.isVisible()
        ui._apply_language("zh")
        ui.mode_box.setCurrentIndex(ui.mode_box.findData("watch"))
        assert ui.pnl_tabs.currentIndex() == 0 and ui.views[account].isHidden()
        assert not background.dialog.isVisible() and page.parentWidget() is ui.paper_host
        assert page.running and page.path.read_bytes() == ledger
        assert not ui.following and not refresh.called and not resume.called
        page.stop()
        page.mode.setCurrentIndex(0)
        page.quotes.clear()
        page.trials.clear()
        page.inputs[0].clear()
        page.batch = ()
        page.render()
    ui._on_mode_change()
    ui.pnl_tabs.setCurrentIndex(prior[1])
    ui._binance_tab(prior[0])


def verify_trials(ui, app):
    from PySide6.QtWidgets import QMessageBox
    from pathlib import Path
    from tempfile import TemporaryDirectory
    import time
    from dataclasses import replace
    from copy_engine import _fill
    page = ui.trial_page
    original = i18n.get_language()
    before = ui.nb.currentIndex(), ui.pnl_tabs.currentIndex()
    ui.paper_btn.click()
    assert ui.nb.currentIndex() == 0 and ui.pnl_tabs.currentIndex() == 3
    ui._show_guide()
    from core.guide_assets import PAGES
    assert PAGES[ui.guide.tabs.currentIndex()][0] == "trials" and not ui.guide.preview.image.isNull()
    ui.guide.close()
    current = ui.edit_pid.text(), ui.mode_box.currentData(), ui.following
    pid = "99887766554433221"
    with TemporaryDirectory() as folder, patch.object(page, "path", Path(folder)/"trial.json"), \
            patch.object(ui, "_offline", False), patch.object(ui, "_net_allowed", True), \
            patch.object(page, "poll") as poll, patch.object(ui, "force_refresh") as refresh:
        page.inputs[0].setText(pid)
        page.inputs[1].setText(pid)
        page.toggle()
        assert not page.running and not poll.called
        page.inputs[1].clear()
        page.mode.setCurrentIndex(1)
        page.toggle()
        assert page.running and poll.call_count == 1
        now = int(time.time())
        fill = replace(_fill("OPEN", "2026-11-05 12:00:01", 100, 10), order_ms=(now-10)*1000)
        close = replace(fill, action="CLOSE", order_ms=(now-1)*1000, price=110, qty=5)
        sample = {pid: ([fill, close], 10000, "Trial Name")}
        page.batch = (pid,)
        page.finish(page.epoch, sample, {"BTCUSDT": 115})
        assert page.orders.rowCount() == 2 and page.summary.item(0, 2).text() == "+12.50"
        assert page.timer.isActive() and page.report.isEnabled()
        ui._apply_language("en")
        page.tabs.setCurrentIndex(1)
        assert page.holdings.item(0, 2).text() == "0.5"
        assert page.summary.horizontalHeaderItem(2).text() == "Total P&L"
        report = page.weekly()
        from ui.paper_insights import PaperInsights
        from ui.paper_art import render
        from simulation.insights import compare
        assert page.analysis.text() == "Analyze and share" and page.analysis.isEnabled()
        dialog = PaperInsights(page, page.current_index())
        assert dialog.values[0].text() == "+0.50%"
        dialog.tabs.setCurrentIndex(1)
        assert not dialog.preview.image.isNull() and "Trial Name" in dialog.preview.accessibleDescription()
        dialog.tabs.setCurrentIndex(2)
        dialog.period.setCurrentIndex(0)
        poster = dialog.preview.image
        assert poster.width() == 1080 and poster.height() == 620
        renamed = replace(dialog.main, name="Other identity")
        assert poster == render(compare([renamed], 7), [renamed.name], True, poster=True,
                                incomplete=renamed.incomplete)
        png = Path(folder)/"paper.png"
        with patch("ui.paper_insights.QFileDialog.getSaveFileName", return_value=(str(png), "PNG")):
            dialog.save_btn.click()
        assert png.read_bytes().startswith(b"\x89PNG")
        dialog.tabs.setCurrentIndex(0)
        assert dialog.preview.image is None
        dialog.close()
        dialog.deleteLater()
        import csv
        destination = Path(folder)/"paper.csv"
        with patch("ui.review_export.QFileDialog.getSaveFileName", return_value=(str(destination), "CSV")):
            page.export.click()
        raw = destination.read_text(encoding="utf-8-sig")
        assert "Trial Name" not in raw and pid not in raw and not any("一" <= c <= "龥" for c in raw)
        head, opened, closed = list(csv.reader(raw.splitlines()))
        assert head[0] == "Public order time" and opened[7] == ""
        assert list(map(float, closed[7:])) == [5., 1005., .005]
        assert "Trial Name" not in report and pid not in report and "+0.50%" in report
        assert not any("一" <= c <= "龥" for c in report)
        page.tabs.setCurrentIndex(3)
        assert page.curve.stepped and page.curve._pts[-1][1] == 1005
        assert "1,005.00 USDT" in page.curve_title.text() and "100.0%" in page.curve_title.text()
        page.tabs.setCurrentIndex(2)
        assert page.attribution.item(0, 7).text() == "+0.50%"
        page.batch = ("other",)
        page.finish(page.epoch, {}, {"BTCUSDT": 140})
        assert page.summary.item(0, 2).text() == "+12.50"
        page.finish(page.epoch, {}, {})
        assert page.summary.item(0, 2).text() == "+12.50"
        page.batch = (pid,)
        epoch = page.epoch
        page.toggle()
        page.finish(epoch, {}, {})
        assert not page.running and not page.timer.isActive() and not page.errors
        page.trials = []
        page.restore()
        assert len(page.trials) == 1 and not page.running and poll.call_count == 1
        assert page.trials[0].replay({}).realized == 5
        from ui.trial_access import ExtraTraders, VerifyStar
        from ui.trials import TrialPage
        from network import github_star
        from simulation.trial import Trial
        with patch.object(github_star, "client_id", return_value=""), \
                patch.object(github_star, "cli_path", return_value=None) as cli_path, \
                patch.object(github_star, "cli_verify") as cli_verify:
            setup = VerifyStar(page)
            assert not setup.install_cli.isHidden() and setup.action.isEnabled()
            assert "GitHub CLI" in setup.note.text()
            cli_path.return_value = "/mock/gh"
            setup.action.click()
            assert setup.install_cli.isHidden() and setup.cli
            cli_verify.assert_not_called()
            setup.reject()
            setup.deleteLater()
        with patch.object(github_star, "client_id", return_value="example"), \
                patch.object(github_star, "cli_path", return_value="/mock/gh"):
            check = VerifyStar(page)
            check.set_deadline(time.monotonic() + 60)
            check.show_code("DEMO-CODE")
            assert check.action.isEnabled() and "Code expires" in check.remaining.text()
            for status in ("missing", "network", "rate_limit", "invalid_token", "expired", "denied", "disabled"):
                check.finish(status)
                assert not check.code.text() and check.action.isEnabled()
                assert not check.countdown.isActive() and not any("一" <= c <= "龥" for c in check.note.text())
            assert check.cli and check.use_cli.isHidden() and "GitHub CLI" in check.action.text()
            assert check.install_cli.isHidden()
            check.finish("invalid_token")
            assert check.cli and "gh auth login" in check.note.text()
            check.reject()
            assert check.cancel.is_set()
            check.finish("verified")
            assert not check.result()
            check.deleteLater()
        ids = [str(111111111111111+i) for i in range(7)]
        # Deliver queued worker signals only after dismissal, as on a slow network.
        with patch.object(github_star, "client_id", return_value="demo"), \
                patch.object(github_star, "cli_path", return_value=None), \
                patch("ui.trial_access.threading.Thread") as thread, \
                patch.object(github_star, "verify", return_value="verified"):
            fallback = VerifyStar(page)
            fallback.finish("disabled")
            fallback.action.click()
            assert fallback.cli and not fallback.install_cli.isHidden()
            thread.assert_not_called()
            fallback.reject()
            fallback.deleteLater()
            late = VerifyStar(page)
            late.start()
            late.start()
            assert thread.call_count == 1
            late.issued.emit("DEMO-CODE")
            thread.call_args.kwargs["target"]()
            late.reject()
            app.processEvents()
            assert not late.result() and not late.code.text() and late.cancel.is_set()
            late.deleteLater()
        extra = ExtraTraders(page, [pid], [], True)
        extra.editor.setPlainText(pid)
        extra.submit()
        assert extra.note.text().startswith("Remove duplicate")
        extra.editor.setPlainText("\n".join(ids[1:]))
        with patch.object(VerifyStar, "exec", return_value=0) as verify:
            extra.submit()
            assert verify.called and not extra.result() and not page.verified
            assert extra.editor.toPlainText().splitlines() == ids[1:]
        extra.deleteLater()

        def add_free(dialog):
            dialog.editor.setPlainText("\n".join(ids[1:3]))
            dialog.submit()
            return dialog.result()
        with patch.object(VerifyStar, "exec", side_effect=AssertionError), \
                patch.object(ExtraTraders, "exec", new=add_free):
            page.manage()
            assert not page.verified and [t.pid for t in page.trials] == [pid, *ids[1:3]]
            assert not page.extras
        with patch.object(VerifyStar, "exec", return_value=0):
            page.manage()
            assert not page.verified and len(page.trials) == 3
        def append(dialog):
            dialog.editor.setPlainText("\n".join(ids[3:]))
            dialog.submit()
            return dialog.result()
        with patch.object(VerifyStar, "exec", return_value=1), \
                patch.object(ExtraTraders, "exec", new=append):
            page.manage()
            assert page.verified and len(page.trials) == 7
            assert page.trials[0].replay({}).realized == 5
            assert "verified" not in page.path.read_text()
            page.verified = False
            page.restore()
            page.render()
            assert page.extras == ids[3:] and not page.verified
            assert page.summary.item(3, 7).text() == "Verify Star"
            page.manage()
            assert page.verified and page.summary.item(3, 7).text() != "Verify Star"
            assert page.cursor == 3 and not page.running
        from ui.trial_access import OrganizeTraders
        # Display order must not become the order for sync, removal or export.
        page.trials[4].update([fill, replace(close, price=180)], 10000, "Paper Alpha", now+2)
        page.render()
        original_ids = [x.pid for x in page.trials]
        page.summary.setCurrentCell(0, 0)
        page.summary.horizontalHeader().sectionClicked.emit(3)
        assert page.current_index() == 0 and page.summary.currentRow() == 1
        assert page.summary.item(0, 3).text() == "+40.00"
        page.summary.setCurrentCell(0, 0)
        page.summary.horizontalHeader().sectionClicked.emit(3)
        assert page.current_index() == 4 and page.summary.currentRow() == 1
        assert page.summary.item(2, 3).text() == "—"
        page.search.setText("alpha")
        assert page.summary.rowCount() == 1 and page.current_index() == 4
        page.tabs.setCurrentIndex(3)
        assert "1,040.00 USDT" in page.curve_title.text()
        with patch("ui.review_export.QFileDialog.getSaveFileName", return_value=(str(destination), "CSV")):
            page.export.click()
        assert float(list(csv.reader(destination.read_text(encoding="utf-8-sig").splitlines()))[-1][8]) == 1040
        organizer = OrganizeTraders(page)
        assert organizer.rows.currentRow() == 4
        organizer.reject()
        organizer.deleteLater()
        page.search.setText("no match")
        assert page.summary.rowCount() == 0 and not page.export.isEnabled() and not page.curve_title.text()
        page.search.setText(pid)
        assert page.current_index() == 0 and page.summary.rowCount() == 1
        page.reset_view.click()
        assert page.view_indices == list(range(7)) and [x.pid for x in page.trials] == original_ids
        page.restore()
        page.render()
        page.summary.setCurrentCell(0, 0)
        before_save = page.path.read_bytes()
        with patch.object(page.trials[1], "encoded", side_effect=ValueError):
            assert not page.save() and page.path.read_bytes() == before_save
            assert not page.storage_warning.isHidden()
        assert page.save() and page.storage_warning.isHidden()
        def reorder(dialog):
            dialog.down.click()
            dialog.rows.setCurrentRow(3)
            dialog.remove.click()
            dialog.submit()
            return dialog.result()
        with patch.object(OrganizeTraders, "exec", new=reorder), \
                patch("ui.trial_access.QMessageBox.question", return_value=QMessageBox.No):
            page.organize_list()
            assert page.path.read_bytes() == before_save and page.trials[0].pid == pid
        with patch.object(OrganizeTraders, "exec", new=reorder), \
                patch("ui.trial_access.QMessageBox.question", return_value=QMessageBox.Yes):
            with patch.object(page, "save", return_value=False):
                page.organize_list()
                assert page.trials[0].pid == pid
            page.organize_list()
            assert page.summary.currentRow() == 1
            assert [t.pid for t in page.trials] == [ids[1], pid, ids[2], *ids[4:]]
            page.restore()
            assert page.extras == ids[4:] and page.trials[1].replay({}).realized == 5
        # One trader missing a quote must not alter another batch, even after reordering.
        page.verified = False
        page.running = True
        page.render()
        page.batch = (pid,)
        page.finish(page.epoch, sample, {"BTCUSDT": 115})
        assert page.summary.item(1, 2).text() == "+12.50"
        keep = page.results[1]
        page.batch = (ids[1],)
        page.finish(page.epoch, {}, {"BTCUSDT": 900})
        assert page.results[1] is keep and page.summary.item(1, 2).text() == "+12.50"
        assert page.summary.item(3, 7).text() == "Verify Star"
        page.stop()
        page.trials = [Trial(x, 1000, now) for x in ids]
        page.extras = ids[3:]
        page.running = True
        page.cursor = 0
        with patch("ui.trials.threading.Thread"):
            for verified, expected in ((False, ids[:3]), (False, ids[:3]), (True, ids[:3]),
                                       (True, ids[3:6]), (True, ids[6:]), (True, ids[:3])):
                page.verified = verified
                page.busy = False
                TrialPage.poll(page)
                assert list(page.batch) == expected
                if verified:
                    assert f"{ids.index(expected[0])//3 + 1}/3" in page.status.text()
                else:
                    assert page.status.text() == "Syncing first 3"
            interrupted = page.batch
            old_epoch = page.epoch
            page.stop()
            page.running = True
            page.busy = False
            TrialPage.poll(page)
            assert page.batch == interrupted and page.epoch != old_epoch
        page.busy = page.verified = False
        with patch("ui.trials.QMessageBox.question", return_value=QMessageBox.Yes):
            page.reset()
        assert not page.trials and not page.summary.rowCount()
        assert page.path.read_text() == "[]"
        # A damaged entry cannot discard good records or unlock the full list.
        import json
        ledger = page.path
        damaged = json.dumps([Trial(x, 1000, now).dump() for x in ids] + [None]).encode()
        ledger.write_bytes(damaged)
        page.restore()
        page.render()
        assert page.path is None and not page.save() and not page.recover_btn.isHidden()
        assert "session-only" in page.storage_warning.text() and ledger.read_bytes() == damaged
        with patch("ui.trials.QMessageBox.question", return_value=QMessageBox.No):
            page.recover_btn.click()
        assert not list(ledger.parent.glob("*.bak"))
        with patch("ui.trials.QMessageBox.question", return_value=QMessageBox.Yes):
            ledger.write_bytes(b"[]")
            page.recover_btn.click()
            assert "Recovery failed" in page.storage_warning.text()
            assert not list(ledger.parent.glob("*.bak")) and ledger.read_bytes() == b"[]"
            ledger.write_bytes(damaged)
            page.recover_btn.click()
        backup, = ledger.parent.glob("*.bak")
        assert backup.read_bytes() == damaged
        assert not page.verified and not page.running and page.path == ledger
        assert page.recover_btn.isHidden() and page.storage_warning.isHidden()
        assert page.summary.item(3, 7).text() == "Verify Star"
        assert [x["pid"] for x in json.loads(ledger.read_bytes())] == ids
        with patch("ui.trials.QMessageBox.question", return_value=QMessageBox.Yes):
            page.reset()
        refresh.assert_not_called()
        assert current == (ui.edit_pid.text(), ui.mode_box.currentData(), ui.following)
    page.tabs.setCurrentIndex(0)
    for edit in page.inputs:
        edit.clear()
    page.mode.setCurrentIndex(0)
    ui._apply_language(original)
    ui.pnl_tabs.setCurrentIndex(before[1])
    ui._binance_tab(before[0])
    app.processEvents()


def verify_studio(ui, app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QDialog
    from ui.star_studio import StudioSheet, studio_for
    from ui.trial_access import VerifyStar
    from ui.live_poster import render_okx
    from core.okx_review import pnl_window
    from decimal import Decimal

    studio = ui.studio
    start = ui.theme.current
    assert not studio.verified and studio_for(ui.trial_page) is None
    sheet = StudioSheet(studio)
    assert not sheet.verify.isEnabled() and not sheet.focus.isEnabled()
    studio.set_night(True)
    assert ui.theme.current == start
    with patch.object(ui.trial_page, "verified", False), patch.object(ui, "_offline", False), \
            patch.object(ui, "_net_allowed", True), \
            patch.object(VerifyStar, "exec", side_effect=[QDialog.Rejected, QDialog.Accepted]):
        sheet.refresh()
        sheet.verify.click()
        assert not studio.verified
        sheet.verify.click()
        assert studio_for(ui.okx_page) is studio and sheet.night.isEnabled()
        sheet.night.click()
        assert ui.theme.current == "starlight" and ui.cfg["theme"] == start
        report = pnl_window([(1700000000, Decimal(9)), (1700000090, Decimal(6))], "USDT")
        classic = render_okx(report, "demo")
        sheet.cards.styles.setCurrentIndex(1)
        night = render_okx(report, "demo", **studio.card_settings())
        sheet.cards.stars.click()
        assert night != render_okx(report, "demo", **studio.card_settings())
        sheet.cards.stars.click()
        sheet.cards.dates.click()
        assert night != classic and night != render_okx(report, "demo", **studio.card_settings())
        sheet.reset.click()
        assert ui.theme.current == start
        assert studio.card_settings() == dict(skin="classic", stars=True, dates_only=False)
        assert not sheet.night.isChecked() and not sheet.cards.dates.isChecked()
        assert sheet.cards.styles.currentData() == "classic" and sheet.cards.stars.isChecked()
        # Compare renders in the same Qt theme. The old image was drawn before
        # the stylesheet switch, which can change font rasterization on Linux.
        restored = render_okx(report, "demo", **studio.card_settings())
        assert restored == render_okx(report, "demo")
        assert restored != night
        sheet.close()
        ui.activateWindow()
        app.processEvents()
        before = ui.parameter_panel.isHidden()
        QTest.keyClick(ui, Qt.Key_F11)
        assert studio.focused and ui.navigation.isHidden() and ui.okx_page.navigation.isHidden()
        assert ui.focus_actions.indexOf(ui.follow_btn) >= 0
        studio.button.click()
        assert not studio.focused and ui.parameter_panel.isHidden() == before
        assert ui.parameter_actions.indexOf(ui.follow_btn) >= 0
    sheet.deleteLater()
    studio.sync()
    ui.trial_page.render()


def verify_ui(ui, app):
    assert ui._offline and ui.store is None
    verify_studio(ui, app)
    verify_markets(ui, app)
    verify_language(ui, app)
    verify_help(ui, app)
    verify_welcome_and_navigation(ui, app)
    verify_entry_review(ui, app)
    nav = ui.navigation.items
    assert len(nav) == ui.nb.count() == 7
    for width, height in ((980, 600), (1366, 768), (1440, 900)):
        ui.resize(width, height)
        app.processEvents()
        assert ui.width() == width and ui.height() == height
        assert ui.navigation.width() == (66 if width < 1260 else 164)
        for index, button in enumerate(nav):
            button.click()
            app.processEvents()
            assert ui.nb.currentIndex() == index and button.isChecked()
            assert ui.page_heading.text() == ui.nb.tabText(index)
            assert ui.view_switch.isVisible() == (index == 0)
            assert ui.settings_switch.isVisible() == (index == 6)
            for control in (ui.poll_btn, ui.refresh_btn):
                assert control.isVisible()
                assert ui.rect().contains(control.mapTo(ui, control.rect().bottomRight()))
        for i, btn in enumerate(ui.settings_buttons):
            btn.click()
            app.processEvents()
            assert ui.settings_pages.currentIndex() == i and btn.isChecked()
        nav[0].click()
        for i in (1, 2, 0):
            ui.views[i].click()
            app.processEvents()
            assert ui.pnl_tabs.currentIndex() == i and ui.views[i].isChecked()
        if height >= 768:
            assert ui.pnl_tabs.widget(0).verticalScrollBar().maximum() == 0
        ui.terminal.toggle.click()
        assert ui.parameter_panel.isHidden()
        ui.terminal.toggle.click()
        assert ui.parameter_panel.isVisible()

    verify_frame(ui, app)
    saved = ui.cfg["portfolio_id"]
    ui.edit_pid.setText("9990001112223334447")
    with patch.object(ui, "_switch_lead") as switch:
        ui._save_config()
        assert ui.cfg["portfolio_id"] == ui._collect_config()["portfolio_id"] == saved
        switch.assert_not_called()
        ui._apply_lead()
        switch.assert_called_once_with(ui.edit_pid.text(), saved)
    ui.edit_pid.setText(saved)

    # A mode selected but not synchronized must never cancel restored orders.
    with (patch.dict(ui.engine.pending, {"BTCUSDT": object()}),
          patch.object(ui.mode_box, "currentData", return_value="testnet"),
          patch.object(ui, "_account_matches", return_value=False),
          patch.object(ui, "_explain") as blocked,
          patch.object(ui.engine, "begin_following", side_effect=AssertionError)):
        assert not ui._switch_lead("9990001112223334447", saved)
        blocked.assert_called_once()

    # A testnet key must not be reused just because both selectors were changed.
    with (patch.dict("os.environ", BINANCE_API_KEY="key", BINANCE_API_SECRET="secret",
                     BINANCE_TESTNET="true"),
          patch.object(ui, "_account_credentials", return_value=("key", "secret")),
          patch.object(ui, "_explain") as explain,
          patch.object(ui.mode_box, "currentData", return_value="live"),
          patch.object(ui.probe_env, "currentData", return_value="live")):
        assert ui._collect_config() is None
        explain.assert_called_once()

    # Exercise the non-simulation save path without creating a trading client.
    with (patch.object(ui.mode_box, "currentData", return_value="testnet"),
          patch.object(ui, "_wallet_equity", 100.0, create=True),
          patch.object(ui, "_config_writable", False),
          patch.object(ui, "_has_credentials", return_value=True),
          patch.dict(ui.cfg)):
        ui._save_config()
        assert 0 < ui.rule.my_equity <= 100

    chart = ui.pnl_curve
    chart.set_data([(200, 130), (10, 100), (20, 90)])
    rect = chart.bounds()
    chart.mouseMoveEvent(SimpleNamespace(
        position=lambda: QPointF(rect.left() + rect.width() * .1, rect.center().y())))
    assert chart._hover == 1 and not chart.grab().isNull()
    chart.set_data([(10, 100)])
    assert chart._hover is None and not chart.grab().isNull()
    chart.set_data([])
    assert not chart.grab().isNull()

    i18n.set_language("en")
    i18n.apply_widget(ui)
    ui.okx_button.click()
    ui.okx_page.navigation.items[1].click()
    assert ui.okx_page.heading.text() == "Closed Positions"
    assert ui.tone_box.itemText(1) == "Chimes"
    ui.binance_button.click()
    nav[5].click()
    ui.pnl_metrics["net"].setText("1234.56")
    i18n.apply_widget(ui)
    assert ui.page_heading.text() == "Risk Center"
    assert ui.pnl_metrics["net"].text() == "1234.56"
    i18n.set_language("zh")
    i18n.apply_widget(ui)
    assert ui.okx_page.heading.text() == "历史平仓"
    assert ui.tone_box.itemText(1) == "玻璃风铃"
    ui.okx_page.pages.setCurrentIndex(0)
    assert ui.page_heading.text() == "风控中心"
    assert ui.pnl_metrics["net"].text() == "1234.56"

    # Deferred exits have no exchange order number yet. They must remain visible
    # both on their own and alongside an order awaiting a receipt.
    from copy_engine import _fill
    journal = ui.engine.journal
    with (patch.object(ui.engine, "risk_locked", False),
          patch.object(journal, "active", {}), patch.object(journal, "deferred", {})):
        event = _fill("CLOSE", "2026-12-21 14:30:00", qty=.75)
        journal.defer(event, .5)
        ui.terminal.refresh(ui)
        assert "平仓待处理" in ui.terminal.values[1].text()
        assert ui.terminal.values[3].text() == "1" and not ui.terminal.unconfirmed.isHidden()
        assert "BTCUSDT" in ui.terminal.order_ids.text() and "50.00%" in ui.terminal.order_ids.text()
        journal.active["ETHUSDT"] = {"cid": "exit_test"}
        ui.terminal.refresh(ui)
        assert "exit_test" in ui.terminal.order_ids.text() and ui.terminal.values[3].text() == "2"
        journal.active.clear()
        journal.discard_deferred(event.key)
        ui.terminal.refresh(ui)
        assert ui.terminal.unconfirmed.isHidden()
        ui.engine.journal.stops = {"BTCUSDT": dict(side="LONG", price=65000, qty=.04,
                                                   status="已挂单", cid="stop_test")}
        ui.terminal.refresh(ui)
        assert "已挂单" in ui.terminal.order_ids.text() and ui.terminal.values[3].text() == "0"
        ui.engine.journal.stops["BTCUSDT"]["status"] = "待核实"
        ui.engine.journal.residuals = {"ETHUSDT": dict(side="SHORT", qty=.1, auto=False, kind="guard")}
        ui.terminal.refresh(ui)
        assert ui.terminal.values[3].text() == "2" and not ui.terminal.resolve.isHidden()
        assert "风控余量 0.1" in ui.terminal.order_ids.text()
        ui.engine.journal.stops["BTCUSDT"].update(status="保护失效（EXPIRED）", inactive=True)
        ui.terminal.refresh(ui)
        assert "止损失效" in ui.terminal.values[1].text()
        assert "EXPIRED" in ui.terminal.order_ids.text()
        from ui.protective_stop import choose_stop
        from PySide6.QtWidgets import QDialog, QPushButton

        def review_dialog(dialog):
            buttons = {b.text(): b for b in dialog.findChildren(QPushButton)}
            assert not buttons["撤销止损…"].isEnabled()
            assert not buttons["确认解除限制…"].isHidden()
            buttons["确认解除限制…"].click()
            return dialog.result()

        with patch.object(QDialog, "exec", review_dialog):
            assert choose_stop(ui, "测试网", journal.stops, "BTCUSDT") == ("BTCUSDT", "review")
        ui.engine.journal.stops.clear()
        ui.engine.journal.residuals.clear()
        ui.terminal.refresh(ui)
        assert ui.terminal.unconfirmed.isHidden() and ui.terminal.resolve.isHidden()
        with patch.object(journal, "proof_errors", {"BTCUSDT|LONG": "成交历史缺少上次核对的记录"}):
            ui.terminal.refresh(ui)
            assert "托管成交待核实" in ui.terminal.values[1].text()
            assert not ui.terminal.retry_proof.isHidden()
            assert "BTCUSDT LONG" in ui.terminal.order_ids.text()
    ui.terminal.refresh(ui)

    # A pending change must stop before the real-account confirmation or worker.
    assert ui.mode_box.currentData() == "dry-run"
    operation = Mock()
    assert ui._account_matches()
    with patch.object(ui, "_broker_epoch", ui._shown_epoch + 1):
        assert not ui._account_matches()
    with patch.object(ui, "_confirm_live", return_value=False) as confirm:
        ui._manual_async(operation, "过期确认", epoch=ui._shown_epoch - 1)
        confirm.assert_not_called()
    with (patch.object(ui, "_broker_sig", ("live", "", "")),
          patch.object(ui, "_confirm_live", return_value=False) as confirm):
        ui._manual_async(operation, "测试")
        confirm.assert_not_called()
        operation.assert_not_called()
        ui.terminal.refresh(ui)
        assert ui.terminal.values[0].text() == "实盘"
    with (patch.object(ui.mode_box, "currentData", return_value="testnet"),
          patch.object(ui, "_broker_sig", ("testnet", "previous", "")),
          patch.object(ui, "_account_credentials", return_value=("new", ""))):
        assert not ui._account_matches()
    verify_events(ui, app)


def verify_adjustments(ui, app):
    from PySide6.QtCore import Qt, QPoint, QTimer
    from PySide6.QtTest import QTest
    from ui.adjust import Adjustment

    initial = ui.edit_leverage.text()
    dlg = Adjustment(ui, "leverage", 1, 20)
    dlg.show()
    app.processEvents()
    target = dlg.values[0].text()
    dlg.field.setText("100")
    assert dlg.slider.value() == 100 and dlg.values[1].text() == "10.00 USDT"
    assert dlg.values[0].text() == target == "1,000.00 USDT"
    for bad in ("", "0", "1.5", "126", "-1", "nan"):
        dlg.field.setText(bad)
        assert not dlg.confirm.isEnabled()
        QTest.keyClick(dlg.field, Qt.Key_Return)
        assert dlg.isVisible()
    dlg.presets[20].click()
    dlg.minus.click()
    assert dlg.value() == "19"
    QTest.mouseClick(dlg.slider, Qt.LeftButton, pos=QPoint(dlg.slider.width()-2, 12))
    assert dlg.value() == "125" and not dlg.plus.isEnabled()
    QTest.keyClick(dlg, Qt.Key_Escape)
    assert not dlg.isVisible() and not dlg.result()
    dlg.deleteLater()

    def enter(value, cancel=False):
        modal = app.activeModalWidget()
        if isinstance(modal, Adjustment):
            modal.field.setText(value)
            QTest.keyClick(modal.field, Qt.Key_Escape if cancel else Qt.Key_Return)
            if modal.isVisible():
                modal.reject()

    QTimer.singleShot(0, lambda: enter("7.8"))
    ui.multiplier_box.click()
    assert ui.multiplier_box.currentData() == 7.8 and ui.edit_leverage.text() == initial
    QTimer.singleShot(0, lambda: enter("37", True))
    ui.edit_leverage.click()
    assert ui.edit_leverage.text() == initial
    QTimer.singleShot(0, lambda: enter("37"))
    ui.edit_leverage.click()
    assert ui.edit_leverage.text() == "37" and ui.multiplier_box.currentData() == 7.8
    ui.edit_leverage.setText(initial)
    ui.multiplier_box.setCurrentIndex(9)


def verify_events(ui, app):
    import threading
    import time
    ui._timer.stop()
    app.processEvents()
    marker = "qt-worker-delivery"
    producer = threading.Thread(target=ui.events.put, args=(("log", "INFO", marker),))
    producer.start()
    producer.join()
    app.processEvents()
    assert any(item[2] == marker for item in ui.log_records)

    from core.messages import AccountPositions, ExecutionDone, LeadBatch, SessionKey
    with patch.object(ui.runtime, "_spawn") as spawn:
        for name in ("first", "old", "latest"):
            ui.events.put(LeadBatch(ui.runtime.key, [name], {}))
        app.processEvents()
        spawn.assert_called_once()
        assert ui.runtime.engine_busy
        ui.events.put(ExecutionDone(spawn.call_args.args[2]))
        app.processEvents()
        assert spawn.call_count == 2
        assert spawn.call_args.args[3].fills == ["latest"]
        ui.events.put(ExecutionDone(spawn.call_args.args[2]))
        app.processEvents()
        assert not ui.runtime.engine_busy and spawn.call_count == 2

    ui.running.set()
    ui._set_poll_button(True)
    ui.rule.signal_max_age_s = int(ui._inputs["signal_max_age_s"].text())
    ui._process_sync([])
    with patch.dict(ui.cfg, user_stream=True), patch.object(ui, "_render_pnl") as render:
        previous = ui._snapshot_time
        epoch, key = ui._broker_epoch, ui.runtime.key
        for broker, token in ((epoch-1, key), (epoch, SessionKey(key.generation-1, key.revision)),
                              (epoch, SessionKey(key.generation, key.revision-1))):
            ui.events.put(AccountPositions(token, broker, [], 0, ui._comparison))
        app.processEvents()
        render.assert_not_called()
        ui.events.put(AccountPositions(key, epoch, [], 0, ui._comparison))
        app.processEvents()
        render.assert_called_once()
        assert ui._snapshot_time == previous
    assert not ui._preflight_issue(ui._collect_config()), ui._preflight_issue(ui._collect_config())
    verify_adjustments(ui, app)
    previous_leverage = ui.edit_leverage.text()
    ui.edit_leverage.setText("100")
    assert ui.multiplier_hint.property("state") == "danger"
    assert ui.multiplier_box.currentData() == 1
    ui.edit_leverage.setText(previous_leverage)
    assert ui.multiplier_box.count() == 100 and ui.runtime.config["copy_multiplier"] == 1
    for index, factor in ((0, 0.1), (4, 0.5), (14, 1.5), (99, 10)):
        ui.multiplier_box.setCurrentIndex(index)
        assert ui._collect_config()["copy_multiplier"] == factor
        assert ui._preflight_issue(ui._collect_config())
    ui.multiplier_box.setCurrentIndex(9)
    with patch.object(ui, "_confirm_start", return_value=False) as confirm:
        ui.toggle_follow()
        confirm.assert_called_once()
        assert not ui.following
    with patch.object(ui, "_snapshot_time", time.monotonic()-3600):
        assert ui._preflight_issue(ui._collect_config())
    with patch.object(ui, "_confirm_start", return_value=True):
        ui.toggle_follow()
        assert ui.following and not ui._inputs["signal_max_age_s"].isEnabled()
        assert not ui.multiplier_box.isEnabled()
        with patch.object(ui, "run_once") as sync:
            ui.force_refresh()
            sync.assert_not_called()
    ui.stop_polling()
    assert not ui.following and not ui.running.is_set()
    assert ui.multiplier_box.isEnabled()


def verify_frame(ui, app):
    def assert_corners(rounded):
        app.processEvents()
        image = ui.grab().toImage()
        edge = 0 if rounded else 255
        for x in (0, image.width() - 1):
            for y in (0, image.height() - 1):
                assert image.pixelColor(x, y).alpha() == edge, (x, y, rounded)
        assert image.pixelColor(image.width() // 2, image.height() // 2).alpha() == 255
        if rounded:
            span = int(ui.radius * image.devicePixelRatio())
            assert any(0 < image.pixelColor(x, y).alpha() < 255
                       for x in range(span) for y in range(span)), "rounded edge must be antialiased"

    assert_corners(True)
    w, h = ui.width(), ui.height()
    # WM_NCHITTEST diagonal resize codes at the visible edges of each arc.
    assert [ui._local_hit(x, y) for x, y in (
        (12, 3), (w - 12, 3), (12, h - 3), (w - 12, h - 3))] == [13, 14, 16, 17]
    assert ui._local_hit(w // 3, 24) == 2  # HTCAPTION
    for button in (ui.btn_min, ui.btn_max, ui.btn_close):
        center = button.mapTo(ui, button.rect().center())
        assert ui._local_hit(center.x(), center.y()) == 1  # HTCLIENT
        assert button.accessibleName()
    original_logo = ui.brand_mark.pixmap().toImage()
    ui._toggle_theme()
    assert original_logo != ui.brand_mark.pixmap().toImage()
    assert ui.brand_mark.pixmap().toImage() == ui.windowIcon().pixmap(
        ui.brand_mark.size(), ui.devicePixelRatioF()).toImage()
    assert_corners(True)
    ui.btn_max.click()
    assert_corners(False)
    assert ui.btn_max.kind == "restore" and ui._local_hit(12, 3) == 2
    ui.btn_max.click()
    assert_corners(True)
    assert ui.btn_max.kind == "max"
    ui._toggle_theme()
    assert original_logo == ui.brand_mark.pixmap().toImage()
    assert_corners(True)
