"""Run python -m desktop.capture_okx from the repo to refresh bilingual OKX screenshots."""
from datetime import datetime
from decimal import Decimal
import os
from pathlib import Path
import socket
import tempfile
from unittest.mock import Mock, patch


CODE = "DEMO000000000001"
ROOT = Path(__file__).resolve().parents[1]


def timestamp(clock):
    when = datetime.fromisoformat("2026-12-18T" + clock)
    return int(when.timestamp() * 1000)


def sample_positions():
    from core.okx import Position

    def leg(ref, coin, side, contracts, units, entry, price, leverage, start, end=None):
        qty, avg, last = map(Decimal, (units, entry, price))
        pnl = qty * (last - avg) * (1 if side == "多" else -1)
        return Position(str(ref), coin + "-USDT-SWAP", side, Decimal(contracts), qty, avg,
                        last, pnl, "USDT", str(timestamp(end or start)), str(timestamp(start)),
                        Decimal(leverage))

    current = [
        leg(1, "BTC", "多", 2, ".02", "96720", "97060", 10, "10:20:42.315"),
        leg(2, "ETH", "空", 4, ".4", "3426.4", "3432.8", 5, "10:06:27.159"),
        leg(3, "SOL", "多", 6, "6", "181.25", "181.87", 5, "09:47:11.542"),
        leg(4, "BTC", "多", 1, ".01", "96840", "97060", 10, "09:22:16.032"),
        leg(5, "ETH", "空", 2, ".2", "3428", "3432.8", 5, "09:13:48.621"),
    ]
    history = [
        leg(6, "SOL", "多", 4, "4", "180.16", "181.23", 5, "09:12:43.321", "10:18:04.786"),
        leg(7, "BTC", "多", 1, ".01", "96910", "96720", 10, "09:03:24.753", "10:13:45.764"),
        leg(8, "ETH", "空", 3, ".3", "3445.9", "3430.3", 5, "09:16:21.047", "09:54:52.021"),
        leg(9, "BTC", "多", 3, ".03", "96500", "96840", 10, "08:43:02.632", "09:26:38.923"),
        leg(10, "ETH", "多", 1, ".1", "3441", "3438.4", 5, "08:13:41.938", "09:02:22.918"),
    ]
    return CODE, current, history, {"winRatio": "0.625"}


def sample_reports(page):
    from core.okx_activity import fills, relationships
    from core.okx_account import holdings, pending
    client = Mock()
    accounts = [
        ("Atlas", "12.31", "2.80", "-0.48", "18.44", "100"),
        ("Vega", "-4.06", "-1.14", "0.07", "8.12", "80"),
        ("Orion", "1.05", "0.31", "0.21", "12.53", "120"),
    ]
    client.request.return_value = [
        dict(uniqueCode=f"DEMO{i:012}", nickName="Demo · " + name, ccy="USDT",
             copyTotalPnl=total, todayPnl=today, upl=upl, margin=margin, copyTotalAmt=budget,
             beginCopyTime=timestamp("10:00:00") - i * 86400000)
        for i, (name, total, today, upl, margin, budget) in enumerate(accounts, 1)]
    from dataclasses import replace
    rows = relationships(client)
    trend = ("9.40", "10.18", "10.06", "11.09", "10.63", "10.35", "11.62",
             "11.28", "11.73", "12.26", "11.82", "12.15", "12.31")
    for i, total in enumerate(trend):
        with patch("core.okx_review.time.time", return_value=timestamp("10:18:00")/1000 + i*15):
            page._finish("pnl", [replace(rows[0], total=Decimal(total)), *rows[1:]], "")
    page.pnl.detail.setChecked(True)
    executions = [
        ("10:20:44.682", "BTC", "buy", "long", "1", "96723", "0", "-0.483615"),
        ("10:18:06.947", "SOL", "sell", "long", "2", "181.21", "2.06", "-0.18121"),
        ("10:06:28.125", "ETH", "sell", "short", "2", "3426.2", "0", "-0.34262"),
        ("09:54:54.821", "ETH", "buy", "short", "1", "3430.6", "1.52", "-0.17153"),
        ("09:47:13.780", "SOL", "buy", "long", "3", "181.28", "0", "-0.27192"),
        ("09:26:39.147", "BTC", "sell", "long", "1", "96835", "3.35", "-0.484175"),
    ]
    client.request.return_value = [
        dict(instId=coin + "-USDT-SWAP", instType="SWAP", ordId=str(4200009-i),
             billId=str(12009-i), side=side, posSide=pos, fillSz=size, fillPx=price,
             fee=fee, feeCcy="USDT", fillTime=timestamp(when), fillPnl=pnl)
        for i, (when, coin, side, pos, size, price, pnl, fee) in enumerate(executions)]
    client.request.return_value.append(dict(client.request.return_value[0], billId="12100",
                                            fillPx="96721", fillTime=timestamp("10:20:43.512")))
    page._finish("fills", fills(client), "")
    page.fills.detail.setChecked(True)
    client.request.return_value = [
        dict(instType="SWAP", instId=coin+"-USDT-SWAP", posId=str(i), posSide=side, pos=size,
             avgPx=avg, markPx=mark, upl=pnl, ccy="USDT", lever=lever, notionalUsd=value,
             mgnMode=mode, uTime=timestamp(when))
        for i, (coin, side, size, avg, mark, pnl, lever, value, mode, when) in enumerate([
            ("BTC", "long", "2", "96720", "97060", "6.8", "10", "1941.2", "isolated", "10:20:43"),
            ("ETH", "short", "4", "3426.4", "3432.8", "-2.56", "5", "1373.12", "cross", "10:06:27"),
            ("SOL", "long", "6", "181.25", "181.87", "3.72", "5", "1091.22", "isolated", "09:47:11"),
        ])]
    page._finish("holdings", holdings(client), "")
    client.request.return_value = [
        dict(instType="SWAP", instId=coin+"-USDT-SWAP", ordId=order, posSide=side, side=action,
             sz=size, accFillSz=done, px=price, state="live" if done == "0" else "partially_filled",
             ordType=kind, cTime=timestamp(when), uTime=timestamp(when))
        for coin, order, side, action, size, done, price, kind, when in [
            ("BTC", "4200009", "long", "buy", "5", "2", "96721", "limit", "10:20:43"),
            ("ETH", "4200012", "short", "buy", "4", "0", "3400", "post_only", "10:19:12"),
            ("SOL", "4200011", "long", "sell", "3", "0", "189.4", "limit", "10:18:12"),
            ("BTC", "4200010", "long", "sell", "2", "0", "98200", "limit", "10:15:16"),
        ]]
    with patch("ui.okx_account.datetime") as clock:
        clock.now.return_value = datetime.fromtimestamp(timestamp("10:21:00") / 1000)
        page._finish("pending", pending(client), "")
    page.pending.oldest.setChecked(True)


def capture():
    from core.okx import Plan
    import gui

    app = gui.QApplication([])
    app.setStyle("Fusion")
    window = gui.App(enable_store=False)
    window._offline = True
    window.show()
    window.okx_button.click()
    page = window.okx_page
    page.code.setText(CODE)
    page._finish("snapshot", sample_positions(), "")
    sample_reports(page)
    page.form.load(Plan(CODE, "BTC-USDT-SWAP,ETH-USDT-SWAP", "0.5", "100", "15",
                        mode="ratio_copy", take_pct="12", loss_pct="5"))
    from core.guide_assets import OKX_STEMS
    for language, suffix in (("zh", ""), ("en", "-en")):
        window._apply_language(language)
        for index, name in enumerate(OKX_STEMS):
            window.resize(1360, 880 if index == 2 else 820)
            page.pages.setCurrentIndex(index)
            page.status.setText("Sample data  ·  Demo" if suffix else "示例数据  ·  模拟环境")
            for report in (page.feed, *page.private.values()):
                report.stamp.setText("Updated 10:21:00" if suffix else "更新于 10:21:00")
            for _ in range(4):
                app.processEvents()
            assert not page.busy and not any(token.text() for token in page.tokens)
            path = ROOT / "docs" / f"{name}{suffix}.png"
            if not window.grab().save(str(path)):
                raise OSError(path)
            print(path.name, page.heading.text(), window.size(), page.account.height())
    # Offline sample only. No OAuth session, credential or Star state is persisted.
    window.theme.apply("starlight")
    window._recolor()
    window._sync_theme_button()
    window.resize(1360, 820)
    page.pages.setCurrentWidget(page.pnl)
    for language, suffix in (("zh", ""), ("en", "-en")):
        window._apply_language(language)
        page.status.setText("Sample data  ·  Demo" if suffix else "示例数据  ·  模拟环境")
        page.pnl.stamp.setText("Updated 10:21:00" if suffix else "更新于 10:21:00")
        for _ in range(4):
            app.processEvents()
        assert not page.busy and not any(token.text() for token in page.tokens)
        path = ROOT / "docs" / f"star-workspace{suffix}.png"
        if not window.grab().save(str(path)):
            raise OSError(path)
    window.close()


if __name__ == "__main__":
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from core import desktop
    with tempfile.TemporaryDirectory() as folder, patch.object(desktop, "DATA", Path(folder)), \
            patch.object(socket.socket, "connect", side_effect=OSError("offline")), \
            patch.object(socket, "getaddrinfo", side_effect=OSError("offline")):
        try:
            capture()
        finally:
            import logging
            logging.shutdown()
