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
    assert guide.tabs.count() == len(PAGES) == 9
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


def verify_ui(ui, app):
    assert ui._offline and ui.store is None
    verify_markets(ui, app)
    verify_language(ui, app)
    verify_help(ui, app)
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

    with patch.object(ui, "_engine_worker") as worker:
        ui._engine_busy = True
        ui.events.put(("batch", ["old"], ui._cfg, {}))
        ui.events.put(("batch", ["latest"], ui._cfg, {}))
        ui.events.put(("engine_done",))
        app.processEvents()
        for _ in range(50):
            if worker.called:
                break
            time.sleep(.01)
        worker.assert_called_once_with(["latest"], ui._cfg, {})
        ui._engine_busy = False
        assert ui._waiting_batch is None

    ui.running.set()
    ui._set_poll_button(True)
    ui.rule.signal_max_age_s = int(ui._inputs["signal_max_age_s"].text())
    ui._process_sync([])
    with patch.dict(ui.cfg, user_stream=True), patch.object(ui, "_render_pnl") as render:
        previous = ui._snapshot_time
        epoch, generation, cfg = ui._broker_epoch, ui._generation, ui._cfg
        for session in ((epoch-1, generation, cfg), (epoch, generation-1, cfg),
                        (epoch, generation, dict(cfg))):
            ui.events.put(("account_positions", session, [], 0, ui._comparison))
        app.processEvents()
        render.assert_not_called()
        ui.events.put(("account_positions", (epoch, generation, cfg), [], 0, ui._comparison))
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
    assert ui.multiplier_box.count() == 100 and ui._cfg["copy_multiplier"] == 1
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
