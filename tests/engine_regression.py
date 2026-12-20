"""Offline execution scenarios retained from the original engine."""
from __future__ import annotations
import time
import json
import logging
from datetime import datetime
from copy_engine import (CopyEngine, MemoryBroker, PendingOrder, _fill, _make,
                         Fill, Rule, target_position, EXAMPLE_PORTFOLIO_ID,
                         ORDER_TAG, entry_limit_price, replay_lead, wallet_state)

def selftest() -> int:
    opened = _fill("OPEN", "2026-11-13 14:00:00")
    closed = _fill("CLOSE", "2026-11-13 14:05:00")
    reopened = _fill("OPEN", "2026-11-13 14:10:00", price=68100.0)
    results: list[tuple[str, bool, str]] = []

    # A：他开仓后价格上涨、我的更优限价单没成交，随后他止损平仓
    eng, broker = _make(unfilled=True)
    r1 = eng.process([opened, closed])
    r2 = eng.process([opened, closed])          # 下一轮重复拉到同样数据
    ok = (r1["events"] == 2 and r2["events"] == 0
          and not broker.open_orders and not eng.pending
          and not broker.positions
          and any(c[0] == "LIMIT" for c in broker.calls)
          and any(c[0] in ("CANCEL", "CANCEL_ALL") for c in broker.calls))
    results.append(("开仓未成交 + 带单员止损平仓 -> 撤单且不补开", ok,
                    f"r1={r1} r2_events={r2['events']} "
                    f"open_orders={len(broker.open_orders)} "
                    f"my_positions={len(broker.positions)}"))

    # B：同一条开仓事件重复拉取，不能重复挂单
    eng2, broker2 = _make(unfilled=True)
    eng2.process([opened])
    first = len([c for c in broker2.calls if c[0] == "LIMIT"])
    eng2.process([opened])
    second = len([c for c in broker2.calls if c[0] == "LIMIT"])
    ok = first == 1 and second == 1
    results.append(("重复轮询不重复挂单", ok, f"LIMIT 次数 {first} -> {second}"))

    # C：开 -> 平 -> 再开，按时间顺序依次执行
    eng3, broker3 = _make(unfilled=True)
    r3 = eng3.process([opened, closed, reopened])
    ok = (r3["events"] == 3 and len(eng3.pending) == 1
          and len(broker3.open_orders) == 1)
    results.append(("开-平-再开顺序正确", ok,
                    f"{r3} pending={len(eng3.pending)}"))

    # D：入场限价单一直没成交，超时后自动撤单
    eng4, broker4 = _make(unfilled=True)
    eng4.process([opened])
    eng4.pending["BTCUSDT"].created_at -= 400
    eng4.process([])
    ok = not eng4.pending and not broker4.open_orders
    results.append(("超时自动撤单", ok,
                    f"pending={len(eng4.pending)} open_orders={len(broker4.open_orders)}"))

    # E：关掉更优开关 -> 容差内挂限价（多单更高/空单更低），平仓仍无条件撤单
    tol = 0.003
    eng5, broker5 = _make(unfilled=True, better_price_enabled=False,
                          slippage_tol_pct=tol)
    r5 = eng5.process([opened])
    long_limit = [c for c in broker5.calls if c[0] == "LIMIT"][0][4]
    eng5.process([closed])
    ghost_ok = (not broker5.open_orders and not eng5.pending
                and any(c[0] in ("CANCEL", "CANCEL_ALL") for c in broker5.calls))
    eng6, broker6 = _make(unfilled=True, better_price_enabled=False,
                          slippage_tol_pct=tol)
    short_open = _fill("OPEN", "2026-11-13 14:00:00", side="SHORT")
    eng6.process([short_open])
    short_limit = [c for c in broker6.calls if c[0] == "LIMIT"][0][4]
    ok = (long_limit > 68000.0 and short_limit < 68000.0 and ghost_ok
          and len(r5["actions"]) == 1)
    results.append(("关闭更优开关 -> 容差挂价 + 平仓仍撤单", ok,
                    f"多单限价={long_limit} 空单限价={short_limit} "
                    f"撤单={ghost_ok} 本轮动作={len(r5['actions'])}"))

    # F：同一秒的逐笔撮合分两轮返回（聚合结果不同）也不能重复开平
    eng7, broker7 = _make(unfilled=True)
    partial = _fill("OPEN", "2026-11-13 14:00:00", qty=1.0)
    full = _fill("OPEN", "2026-11-13 14:00:00", qty=2.0)
    r7a = eng7.process([partial])
    r7b = eng7.process([full])
    ok = r7a["events"] == 1 and r7b["events"] == 0
    results.append(("跨轮同秒成交不重复开平", ok,
                    f"r7a_events={r7a['events']} r7b_events={r7b['events']}"))

    # G：模拟关掉程序再开 —— seen / pending 从 SQLite 恢复，旧单不重开、新单不漏
    import tempfile
    from pathlib import Path
    from state_store import StateStore
    with tempfile.TemporaryDirectory() as _d:
        db = Path(_d) / "state.db"
        s1 = StateStore(db)
        # 预置 last_run_wall：模拟「已经跟了一段时间后关机」，否则引擎会
        # 按首次跟单走基线、这一轮不开仓，测的就不是重启恢复了。
        s1.set("last_run_wall", time.time())
        # 用当前时间做信号，避免被「重启后 15 分钟外的老开仓不补开」规则吞掉
        g_open = _fill("OPEN", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        eng8, _ = _make(unfilled=True, store=s1)
        eng8.process([g_open])
        s1.close()

        s2 = StateStore(db)
        eng9, _ = _make(unfilled=True, store=s2)
        restored_pending = len(eng9.pending)
        r9 = eng9.process([g_open])
        fresh_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        fresh = _fill("OPEN", fresh_ts, symbol="ETHUSDT")
        r10 = eng9.process([fresh])
        s2.close()
    ok = restored_pending == 1 and r9["events"] == 0 and r10["events"] == 1
    results.append(("重启恢复状态：旧单不重开、新单不漏", ok,
                    f"restored_pending={restored_pending} "
                    f"old_events={r9['events']} new_events={r10['events']}"))

    # H：库是空的但交易所还挂着本程序的单 —— 反向接管，且只接管自己的单。
    #     接管后超时撤单要能生效；账户里手动挂的 ETH 单不能被撤。
    with tempfile.TemporaryDirectory() as _d2:
        s3 = StateStore(Path(_d2) / "state.db")
        eng10, br10 = _make(unfilled=True, store=s3)
        br10.open_orders = [
            {"order_id": 9001, "symbol": "BTCUSDT", "side": "BUY",
             "type": "LIMIT", "price": 67795.99999, "quantity": 0.05,
             "client_order_id": "copy_btcusdt_deadbeef"},
            {"order_id": 9002, "symbol": "ETHUSDT", "side": "SELL",
             "type": "LIMIT", "price": 2000.0, "quantity": 1.0,
             "client_order_id": ""},
        ]
        eng10.process([])
        adopted = sorted(eng10.pending)
        for p in eng10.pending.values():
            p.created_at -= 400
        eng10.process([])
        left = sorted(o["symbol"] for o in br10.open_orders)
        s3.close()

    # 新挂的入场单必须自带标记，否则下次重启就认不回来
    eng11, br11 = _make(unfilled=True)
    eng11.process([_fill("OPEN", "2026-11-13 14:00:00")])
    tagged = bool(br11.open_orders) and all(
        str(o["client_order_id"]).startswith(ORDER_TAG)
        for o in br11.open_orders)
    ok = (adopted == ["BTCUSDT"] and left == ["ETHUSDT"]
          and not eng10.pending and tagged)
    results.append(("交易所挂单对账：只接管本程序单并纳入超时撤单", ok,
                    f"adopted={adopted} 撤后剩余={left} "
                    f"pending={len(eng10.pending)} 新单带标记={tagged}"))

    # I：下单请求失败（网络断）不能被 seen 吞掉，恢复后下一轮必须补开
    eng12, br12 = _make(unfilled=True, fail_orders=True)
    r12 = eng12.process([opened])
    br12.fail_orders = False
    r13 = eng12.process([opened])
    ok = (r12["events"] == 1 and r12["opened"] == 0
          and r13["events"] == 1 and r13["opened"] == 1)
    results.append(("下单失败不吞事件：网络恢复后下一轮补开", ok,
                    f"首轮={r12['events']}/{r12['opened']} "
                    f"次轮={r13['events']}/{r13['opened']}"))

    # J：关机两小时、期间带单员平仓 —— 重启后过老的 CLOSE 必须仍然执行，
    #     但过老的 OPEN 依旧不能补开。
    with tempfile.TemporaryDirectory() as _d3:
        s4 = StateStore(Path(_d3) / "state.db")
        eng13, _ = _make(unfilled=True, store=s4)
        eng13.process([opened])
        s4.set("last_run_wall", time.time() - 7200)
        s4.close()

        s5 = StateStore(Path(_d3) / "state.db")
        eng14, br14 = _make(unfilled=True, store=s5)
        stale_close = _fill("CLOSE", "2026-11-13 14:05:00")
        r14 = eng14.process([stale_close])
        stale_open = _fill("OPEN", "2026-11-13 14:00:00", symbol="ETHUSDT")
        r15 = eng14.process([stale_open])
        s5.close()
    # dry-run 的挂单不持久化，重启后内存里已经没有单可撤 —— 撤单路径照样
    # 执行了（查一次挂单簿），只是没有实际撤单动作。断言看「结果干净」。
    closed_ok = r14["cancel_only"] == 1 and not br14.open_orders
    ok = closed_ok and r15["events"] == 0
    results.append(("关机期间带单员平仓：重启仍撤单，老开仓仍不补", ok,
                    f"仅撤单={r14['cancel_only']} "
                    f"stale_open_events={r15['events']}"))

    # ---- 以下用测试交易员流水样本：换人 + 部分平仓多场景 ----
    # 测试接口样本（数量/价格/名义均为测试值）。
    real_history = [
        Fill(ts="2026-11-13 20:06:12", action="OPEN", side="LONG",
             symbol="SNDKUSDT", price=945.91, qty=0.24, notional=227.02),
        Fill(ts="2026-11-13 20:41:56", action="CLOSE", side="LONG",
             symbol="ETHUSDT", price=1959.08, qty=10.0, notional=19590.80),
        Fill(ts="2026-11-13 21:38:14", action="CLOSE", side="LONG",
             symbol="ETHUSDT", price=1984.07, qty=20.0, notional=39681.40),
        # 历史已平的仓位：开 + 平配对，重放后不应残留、不能跟
        Fill(ts="2026-11-13 20:30:00", action="OPEN", side="SHORT",
             symbol="ZECUSDT", price=900.0, qty=10.0, notional=9000.0),
        Fill(ts="2026-11-13 20:50:00", action="CLOSE", side="SHORT",
             symbol="ZECUSDT", price=910.0, qty=10.0, notional=9100.0),
    ]
    new_open = Fill(ts="2026-11-13 21:39:00", action="OPEN", side="LONG",
                    symbol="BTCUSDT", price=68000.0, qty=1.0,
                    notional=68000.0)

    # K：换带单员首轮 —— 历史未平仓位按更优价挂单跟进，已平仓位不跟
    with tempfile.TemporaryDirectory() as _d4:
        s6 = StateStore(Path(_d4) / "state.db")
        s6.set("last_run_wall", time.time())
        s6.set("lead_portfolio_id", "1111111111111111111")   # 旧交易员
        s6.mark_seen(["ETHUSDT|LONG|CLOSE|2026-11-13 18:30:24"])
        eng15, br15 = _make(unfilled=False, store=s6,
                            portfolio_id="2222222222222222222")
        r16 = eng15.process(real_history)
        first_calls = [c for c in br15.calls if c[0] == "LIMIT"]
        hist = [a for a in r16["actions"] if a.get("historical")]
        # L：模拟 seen 被 TTL 淘汰，历史仓位也不能重复挂单
        for k in list(eng15.seen):
            eng15.seen[k] = time.monotonic() - 10000
        r17 = eng15.process(real_history)
        revive_calls = len([c for c in br15.calls if c[0] == "LIMIT"])
        # M：换人之后出现的全新开仓，仍然要正常跟
        r18 = eng15.process(real_history + [new_open])
        new_calls = len([c for c in br15.calls if c[0] == "LIMIT"])
        s6.close()
    ok = (r16.get("baseline") is True and r16["opened"] == 1
          and len(hist) == 1 and hist[0]["symbol"] == "SNDKUSDT"
          and hist[0]["limit"] < 945.91        # 多单只挂更优价，不追高
          and len(first_calls) == 1
          and r17["opened"] == 0 and revive_calls == 1
          and r18["opened"] == 1 and new_calls == 2)
    results.append(("换人：历史未平仓位按更优价跟、已平不跟、新单照跟", ok,
                    f"历史单={r16['opened']} 品种={hist[0]['symbol'] if hist else '-'} "
                    f"limit={hist[0]['limit'] if hist else '-'} "
                    f"淘汰后={r17['opened']} 新开={r18['opened']} "
                    f"LIMIT={new_calls}"))

    # N：他开 1000u 的 BTC 多单、平 200u —— 我方只平 20%，不能整仓平
    eng16, br16 = _make(unfilled=False)
    big = _fill("OPEN", "2026-11-13 14:00:00", price=1000.0, qty=1.0)
    eng16.process([big])
    my0 = br16.positions.get("BTCUSDT", 0.0)
    part = _fill("CLOSE", "2026-11-13 14:05:00", price=1000.0, qty=0.2)
    # 每轮传全量窗口（真实轮询如此），重放才能算出这笔 CLOSE 的平前持仓
    r19 = eng16.process([big, part])
    my1 = br16.positions.get("BTCUSDT", 0.0)
    act19 = [a for a in r19["actions"] if a["type"] == "CLOSE_FOLLOW"][0]
    ratio_ok = (my0 > 0 and abs((my0 - my1) / my0 - 0.2) < 0.02
                and abs(act19["close_ratio"] - 0.2) < 1e-6
                and act19["close_qty"] is not None)
    results.append(("部分平仓：带单员平 20% 本程序只平 20%", ratio_ok,
                    f"我方 {my0:.4f} -> {my1:.4f} "
                    f"ratio={act19['close_ratio']} qty={act19['close_qty']}"))

    # O：连续部分平仓 + 最后全平，账本要跟着递减，累计比例对齐
    eng17, br17 = _make(unfilled=False)
    eng17.process([big])
    my_start = br17.positions.get("BTCUSDT", 0.0)
    c1 = _fill("CLOSE", "2026-11-13 14:05:00", price=1000.0, qty=0.2)
    c2 = _fill("CLOSE", "2026-11-13 14:10:00", price=1000.0, qty=0.3)
    c3 = _fill("CLOSE", "2026-11-13 14:15:00", price=1000.0, qty=0.5)
    # 每轮都传累积的全量窗口，重放才拿得到每笔 CLOSE 的平前持仓
    r20 = eng17.process([big, c1])
    r21 = eng17.process([big, c1, c2])
    left2 = br17.positions.get("BTCUSDT", 0.0)
    r22 = eng17.process([big, c1, c2, c3])
    left3 = br17.positions.get("BTCUSDT", 0.0)
    a21 = [a for a in r21["actions"] if a["type"] == "CLOSE_FOLLOW"][0]
    a22 = [a for a in r22["actions"] if a["type"] == "CLOSE_FOLLOW"][0]
    ok = (my_start > 0 and left2 > 0 and left3 == 0
          and abs(a21["close_ratio"] - 0.375) < 1e-6
          and a22["close_ratio"] == 1.0
          # 整仓平的 API 参数是 None（=全部），但账本必须记实际数量
          and abs(a22["close_qty"] - left2) < 1e-6
          and a22["side"] == "LONG")
    results.append(("连续部分平仓后全平：比例递减且最终清仓", ok,
                    f"二次ratio={a21['close_ratio']} 剩余={left2:.4f} "
                    f"末次ratio={a22['close_ratio']} 清仓={left3 == 0} "
                    f"末次数量={a22['close_qty']}"))

    # P：账本为 0（本程序没跟过这个方向）时，账户里的仓属于用户自己，
    # 一律不动 —— 宁可留孤儿仓，也不能把用户手动开的仓平掉。
    eng18, br18 = _make(unfilled=False)
    br18.positions["BTCUSDT"] = 1.0
    r23 = eng18.process([_fill("CLOSE", "2026-11-13 14:05:00",
                               price=1000.0, qty=0.2)])
    a23 = [a for a in r23["actions"] if a["type"] == "CLOSE_FOLLOW"][0]
    ok = (abs(br18.positions.get("BTCUSDT", 0.0) - 1.0) < 1e-9
          and r23["cancel_only"] == 1 and a23["our_position"] is False)
    results.append(("账本为 0 时不误平用户自己开的仓", ok,
                    f"剩余={br18.positions.get('BTCUSDT', 0.0)} "
                    f"ratio={a23['close_ratio']}"))

    # Q：运行中点「换带单员」，同样重新建立基线
    with tempfile.TemporaryDirectory() as _d5:
        s7 = StateStore(Path(_d5) / "state.db")
        s7.set("last_run_wall", time.time())
        eng19, br19 = _make(unfilled=False, store=s7)
        eng19.begin_following("9876543210987654321")
        r24 = eng19.process(real_history)
        calls24 = len([c for c in br19.calls if c[0] == "LIMIT"])
        pid = s7.get("lead_portfolio_id", "")
        s7.close()
    ok = (r24.get("baseline") is True and r24["opened"] == 1
          and calls24 == 1 and pid == "9876543210987654321")
    results.append(("运行中换人：重置起点，历史未平仓位按更优价跟", ok,
                    f"baseline={r24.get('baseline')} 历史单={calls24} pid={pid}"))

    # R：运行中接口延迟补回超龄 OPEN —— 不能拿旧价格挂单；同批 CLOSE 仍放行
    eng20, br20 = _make(unfilled=False)
    eng20.rule.signal_max_age_s = 900
    stale_open = _fill("OPEN", "2026-11-13 14:00:00", price=1000.0, qty=1.0)
    stale_close = _fill("CLOSE", "2026-11-13 14:05:00", price=1000.0,
                        qty=0.2)
    r25 = eng20.process([stale_open, stale_close])
    limits25 = [c for c in br20.calls if c[0] == "LIMIT"]
    cancels25 = [c for c in br20.calls if c[0] in ("CANCEL", "CANCEL_ALL")]
    fresh2 = _fill("OPEN", datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                   symbol="ETHUSDT")
    r26 = eng20.process([fresh2])
    # 没有挂单可撤时不会有 CANCEL 记录（先查后撤，不做无谓请求），
    # 关键是「平仓路径没有因为 OPEN 超龄被跳过」：cancel_only 记了 1 次。
    ok = (not limits25 and not br20.open_orders and r25["opened"] == 0
          and r25["cancel_only"] == 1 and r26["opened"] == 1)
    results.append(("超龄开仓信号不挂旧价，平仓信号仍执行撤单", ok,
                    f"超龄opened={r25['opened']} 仅撤单={r25['cancel_only']} "
                    f"新信号opened={r26['opened']}"))

    # U：过期的 OPEN 禁止通过自动补差重新入场
    eng25, br25 = _make(unfilled=False)
    eng25.rule.rebalance = True
    eng25.rule.signal_max_age_s = 900        # 让 14:00 的开仓变成超龄信号
    eng25.needs_baseline = False             # 不建基线，直接走事件链路
    eng25.follow_start_wall = 1794500000.0   # 跟单起点早于 11-13 14:00
    r34 = eng25.process([opened])            # 第一轮：被吞，不下单
    lim1 = len([c for c in br25.calls if c[0] == "LIMIT"])
    r35 = eng25.process([opened])            # 第二轮仍不补过期仓位
    lim2 = len([c for c in br25.calls if c[0] == "LIMIT"])
    qty_after = br25.positions.get("BTCUSDT", 0.0)
    eng25.process([opened])                  # 第三轮：仍不该下单
    lim3 = len([c for c in br25.calls if c[0] == "LIMIT"])
    ok = (r34["opened"] == 0 and lim1 == lim2 == lim3 == 0 and not qty_after)
    results.append(("过期信号：自动补差不能绕过开仓有效期", ok,
                    f"opened={r34['opened']} LIMIT={lim1}->{lim2}->{lim3}"))

    btc1 = Fill(ts="2026-11-13 14:01:11", action="OPEN", side="LONG",
                symbol="BTCUSDT", price=68025.48, qty=6.305,
                notional=428900.66)
    btc2 = Fill(ts="2026-11-13 14:04:34", action="OPEN", side="LONG",
                symbol="BTCUSDT", price=68170.10, qty=8.532,
                notional=581627.30)
    btc_close = Fill(ts="2026-11-13 21:38:50", action="CLOSE", side="LONG",
                     symbol="BTCUSDT", price=69984.80, qty=14.837,
                     notional=1038364.52)

    # S1：先后两次开多 BTC，第二笔是加仓，不能撤掉第一笔的量只跟最后一笔
    eng21, br21 = _make(unfilled=False)
    r27 = eng21.process([btc1])
    lim1 = [c for c in br21.calls if c[0] == "LIMIT"][-1]
    r28 = eng21.process([btc1, btc2])
    lim2 = [c for c in br21.calls if c[0] == "LIMIT"][-1]
    cancels = [c for c in br21.calls if c[0] in ("CANCEL", "CANCEL_ALL")]
    ok = (r27["opened"] == 1 and r28["opened"] == 1
          and lim2[3] > lim1[3]                 # 累计数量更大
          and abs(lim2[4] - 68108.64 * 0.997) < 1.0   # 基准=加权均价
          and not cancels)                     # 加仓只撤自己那笔，不撤全部
    results.append(("真实数字·两次开多 BTC 加仓不丢量", ok,
                    f"首笔qty={lim1[3]} 累计qty={lim2[3]} "
                    f"累计基准价limit={lim2[4]:.2f} 全撤次数={len(cancels)}"))

    # S2：一次平多 14.837 = 6.305 + 8.532，按累计仓位整平
    mine_before = br21.positions.get("BTCUSDT", 0.0)   # 本程序实际持有的量
    r29 = eng21.process([btc1, btc2, btc_close])
    a29 = [a for a in r29["actions"] if a["type"] == "CLOSE_FOLLOW"][0]
    ok = (abs(btc1.qty + btc2.qty - btc_close.qty) < 1e-6
          and r29["opened"] == 0 and a29["close_ratio"] == 1.0
          # 账本记的必须是「我们自己的持仓量」，不是带单员的 14.837
          and mine_before > 0
          and abs(a29["close_qty"] - mine_before) < 1e-9
          and br21.positions.get("BTCUSDT", 0.0) == 0)
    results.append(("真实数字·一次全平数量精确对齐并清仓", ok,
                    f"6.305+8.532={btc1.qty + btc2.qty:.3f} "
                    f"平仓={btc_close.qty} ratio={a29['close_ratio']} "
                    f"我方={mine_before:.4f} 记账={a29['close_qty']:.4f} "
                    f"清仓={br21.positions.get('BTCUSDT', 0.0) == 0}"))

    # S3：ZEC 分两次平空，比例分别约 50% 和 100%，且方向是 SHORT
    zec_open = Fill(ts="2026-11-13 14:00:00", action="OPEN", side="SHORT",
                    symbol="ZECUSDT", price=900.0, qty=399.789,
                    notional=359810.10)
    zec_c1 = Fill(ts="2026-11-13 14:03:58", action="CLOSE", side="SHORT",
                  symbol="ZECUSDT", price=914.94, qty=199.894,
                  notional=182891.18)
    zec_c2 = Fill(ts="2026-11-13 14:04:03", action="CLOSE", side="SHORT",
                  symbol="ZECUSDT", price=920.68, qty=199.895,
                  notional=184039.98)
    eng22, br22 = _make(unfilled=False)
    eng22.process([zec_open])
    r30 = eng22.process([zec_open, zec_c1])
    a30 = [a for a in r30["actions"] if a["type"] == "CLOSE_FOLLOW"][0]
    r31 = eng22.process([zec_open, zec_c1, zec_c2])
    a31 = [a for a in r31["actions"] if a["type"] == "CLOSE_FOLLOW"][0]
    ok = (abs(a30["close_ratio"] - 0.5) < 0.01
          and a31["close_ratio"] == 1.0
          and br22.positions.get("ZECUSDT", 0.0) == 0)
    results.append(("真实数字·ZEC 分两次平空，比例 50% → 100%", ok,
                    f"首平ratio={a30['close_ratio']} "
                    f"次平ratio={a31['close_ratio']} "
                    f"清仓={br22.positions.get('ZECUSDT', 0.0) == 0}"))

    # S4：无我方仓位时他的平仓只撤单，不能记成「平了仓」
    eng23, br23 = _make(unfilled=True)
    r32 = eng23.process([btc_close])
    ok = (r32["closed"] == 0 and r32["cancel_only"] == 1
          and not any(c[0] in ("CLOSE", "LIMIT") for c in br23.calls))
    results.append(("无我方仓位：平仓事件只撤单，不计入 closed", ok,
                    f"closed={r32['closed']} cancel_only={r32['cancel_only']} "
                    f"下单调用={[c[0] for c in br23.calls]}"))

    # S5：历史未平仓位按更优价挂、已平仓位不跟（用真实 BTC/ZEC 数字）
    with tempfile.TemporaryDirectory() as _d6:
        s8 = StateStore(Path(_d6) / "state.db")
        s8.set("last_run_wall", time.time())
        s8.set("lead_portfolio_id", "OLD")
        eng24, br24 = _make(unfilled=False, store=s8, portfolio_id="NEW")
        r33 = eng24.process([btc1, btc2, zec_open, zec_c1, zec_c2])
        hist = [a for a in r33["actions"] if a.get("historical")]
        syms = sorted(a["symbol"] for a in hist)
        s8.close()
    ok = (r33.get("baseline") is True and syms == ["BTCUSDT"]
          and hist[0]["limit"] < 68108.64       # 多单只挂更优价
          and hist[0]["lead_notional"] > 1000000)
    results.append(("真实数字·历史未平 BTC 按更优价跟、已平 ZEC 不跟", ok,
                    f"历史单品种={syms} limit={hist[0]['limit'] if hist else '-'} "
                    f"累计名义={hist[0]['lead_notional'] if hist else '-'}"))

    # ---- T：agent 复查找出的失败路径，必须用用例锁住 ----
    class FragileBroker(MemoryBroker):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            self.fail_cancel = False
            self.fail_positions = False

        def cancel_order(self, symbol, order_id):
            if self.fail_cancel:
                return False
            return super().cancel_order(symbol, order_id)

        def get_positions(self):
            if self.fail_positions:
                raise RuntimeError("simulated position query failure")
            return super().get_positions()

    # T1：撤单失败不能把 CLOSE 永久吞掉，下轮必须重试
    # 必须先挂上一张单 —— 没有挂单时「撤单失败」根本无从谈起。
    fb1 = FragileBroker(unfilled=True)
    eng25, br25 = _make(True, broker=fb1)
    eng25.process([opened])            # 挂一张不成交的入场单
    assert br25.open_orders, "夹具没挂上单"
    t_close = _fill("CLOSE", "2026-11-13 14:05:00")
    fb1.fail_cancel = True
    r34 = eng25.process([t_close])
    queued = "BTCUSDT" in eng25._cancel_retry
    fb1.fail_cancel = False
    r35 = eng25.process([])            # 下一轮补撤
    ok = (r34["events"] == 1 and queued and not eng25.pending
          and not eng25._cancel_retry and not br25.open_orders)
    results.append(("撤单失败：仍消费事件并进补撤队列，下轮撤干净", ok,
                    f"首轮events={r34['events']} 入队={queued} "
                    f"次轮后队列={len(eng25._cancel_retry)} "
                    f"挂单={len(br25.open_orders)}"))

    # T2：get_positions 异常不能误判成「无仓位」
    fb2 = FragileBroker(unfilled=False)
    eng26, br26 = _make(False, broker=fb2)
    br26.positions["BTCUSDT"] = 1.0
    # 账本必须认为「本程序持有 1 张」，否则按新语义这仓算用户自己的，不该平
    eng26._set_filled("BTCUSDT", "LONG", 1.0)
    fb2.fail_positions = True
    r36 = eng26.process([t_close])
    fb2.fail_positions = False
    r37 = eng26.process([t_close])
    ok = (r36["closed"] == 0 and r37["closed"] == 1
          and br26.positions.get("BTCUSDT", 0.0) == 0)
    results.append(("读取持仓失败：事件保留，下轮补平而不是只撤单", ok,
                    f"首轮closed={r36['closed']} 次轮closed={r37['closed']} "
                    f"清仓={br26.positions.get('BTCUSDT', 0.0) == 0}"))

    # T3：历史未平仓位的挂单不受 300s 超时影响
    with tempfile.TemporaryDirectory() as _d7:
        s9 = StateStore(Path(_d7) / "state.db")
        s9.set("last_run_wall", time.time())
        s9.set("lead_portfolio_id", "OLD")
        eng27, br27 = _make(False, store=s9,
                            portfolio_id="9876543210987654321",
                            broker=MemoryBroker(unfilled=True))
        r38 = eng27.process([btc1, btc2])
        for p in eng27.pending.values():
            p.created_at -= 400
        eng27.process([btc1, btc2])
        alive = (len(eng27.pending) == 1
                 and getattr(next(iter(eng27.pending.values())),
                             "historical", False))
        s9.close()
    results.append(("历史未平仓位挂单：超过 300s 也不被超时撤掉", alive,
                    f"基线挂单={r38['opened']} 超时后仍在={len(eng27.pending)}"))

    # T4：旧挂单已部分成交时，加仓只补差额，不按全量重复开
    eng28, br28 = _make(unfilled=False)
    eng28.process([btc1])
    br28.positions["BTCUSDT"] = 0.10      # 模拟旧单成交了 0.10
    r39 = eng28.process([btc1, btc2])
    last_qty = [c for c in br28.calls if c[0] == "LIMIT"][-1][3]
    # 账本按「事件应持」记账后，这里刻意不把账本降到真实持仓：
    # 那与「手动平仓不补回」不可区分（都是持仓比账本少）。
    # 于是差额只按账本算 —— 方向偏保守：宁可少开，不许多开。
    ok = (r39["opened"] == 1 and last_qty < 0.496
          and last_qty + 0.21 <= 0.496 + 1e-6)
    results.append(("旧单部分成交：只按账本差额补，绝不超过累计目标", ok,
                    f"目标累计=0.496 已成交=0.10 本次挂单={last_qty}"))

    # T5：平仓价与开仓价不同，累计基准价不能被平仓名义拉偏
    p_open = _fill("OPEN", "2026-11-13 14:00:00", price=1000.0, qty=1.0)
    p_close = _fill("CLOSE", "2026-11-13 14:05:00", price=2000.0, qty=0.5)
    p_open2 = _fill("OPEN", "2026-11-13 14:10:00", price=1000.0, qty=1.0)
    from position_ledger import replay as _replay
    ctx = _replay([p_open, p_close, p_open2]).open_context[p_open2.key]
    ok = abs(ctx["avg"] - 1000.0) < 1e-6
    results.append(("平仓价≠开仓价：累计名义按开仓价核销，基准不漂移", ok,
                    f"加仓基准={ctx['avg']:.2f}（应=1000.00）"))

    # T5：他浮亏时加仓，分母用钱包余额（剔除未实现盈亏），仓位不放大
    eng29, br29 = _make(unfilled=True)
    eng29.process([btc1], lead_balance=300000.0, marks={"BTCUSDT": 68025.48})
    qty0 = [c for c in br29.calls if c[0] == "LIMIT"][-1][3]
    # 价格跌到 60000，他浮亏 12 万，marginBalance 同步缩水；钱包余额不变
    unreal = ((60000.0 - 68025.48) * 6.305
              + (60000.0 - 68170.10) * 8.532)
    margin_after = 300000.0 + unreal
    eng29.process([btc1, btc2], lead_balance=margin_after,
                  marks={"BTCUSDT": 60000.0})
    qty1 = [c for c in br29.calls if c[0] == "LIMIT"][-1][3]
    # 若按 marginBalance 做分母，目标会放大到 5.6 倍，qty 约 0.82
    wrong = 1010527.96 / margin_after * 10000.0 / 67904.32
    ok = (abs(qty1 - 0.496) < 0.01 and qty1 < wrong * 0.7
          and abs(eng29.lead_wallet - 300000.0) < 1e-3
          and not eng29.fund_changes)
    results.append(("带单员浮亏 12 万时加仓：分母仍为钱包余额，仓位不放大", ok,
                    f"首笔={qty0} 加仓后={qty1} 按marginBalance会={wrong:.3f} "
                    f"wallet={eng29.lead_wallet:.2f} 误报资金变动={len(eng29.fund_changes)}"))

    # T6：钱包余额变化只更新计算基数，**不推断出入金**
    # （公开接口没有出入金流水，任何「转入/转出」都是编造）
    eng30, br30 = _make(unfilled=True)
    eng30.process([], lead_balance=300000.0, marks={})
    eng30.process([], lead_balance=250000.0, marks={})
    eng30.process([], lead_balance=249999.0, marks={})
    ok = (not eng30.fund_changes
          and abs(eng30.lead_wallet - 249999.0) < 1e-3)
    results.append(("钱包余额变化只更新基数，不推断为出入金", ok,
                    f"资金变动记录={len(eng30.fund_changes)} "
                    f"wallet={eng30.lead_wallet:.2f}"))

    # T7：平仓实现盈亏改变钱包余额，但不算出入金
    eng31, br31 = _make(unfilled=False)
    eng31.process([btc1], lead_balance=300000.0, marks={"BTCUSDT": 68025.48})
    # 他平仓赚了 2 万：钱包余额 32 万，marginBalance 同步到 32 万
    eng31.process([btc1, btc_close], lead_balance=320000.0,
                  marks={"BTCUSDT": 68025.48})
    ok = (not eng31.fund_changes and abs(eng31.lead_wallet - 320000.0) < 1e-3)
    results.append(("平仓已实现盈亏：钱包余额跟随，但不误报为出入金", ok,
                    f"资金变动={len(eng31.fund_changes)} "
                    f"wallet={eng31.lead_wallet:.2f}"))

    # T6：dry-run 的真实撮合语义 —— 价格没到限价就不许成交
    br32 = MemoryBroker(unfilled=False, auto_fill=False)
    br32.place_limit_order("BTCUSDT", "BUY", 0.5, 67796.0)
    br32.place_limit_order("ZECUSDT", "SELL", 2.0, 950.0)
    got_hi = br32.match_orders({"BTCUSDT": 69480.0, "ZECUSDT": 900.0})
    still = len(br32.open_orders)
    got_lo = br32.match_orders({"BTCUSDT": 67700.0, "ZECUSDT": 960.0})
    ok = (got_hi == [] and still == 2 and sorted(got_lo) == ["BTCUSDT", "ZECUSDT"]
          and abs(br32.positions.get("BTCUSDT", 0.0) - 0.5) < 1e-9
          and abs(br32.positions.get("ZECUSDT", 0.0) + 2.0) < 1e-9
          and abs(br32.entry["BTCUSDT"] - 67796.0) < 1e-9
          and not br32.open_orders)
    results.append(("模拟撮合：买单价跌到限价才成交、卖单涨到才成交", ok,
                    f"价格未到={got_hi} 挂着={still} 成交={got_lo} "
                    f"持仓={br32.positions}"))

    # 撮合成交后才算「已有仓位」：同价位重复挂单只补差额
    br33 = MemoryBroker(unfilled=False, auto_fill=False)
    br33.place_limit_order("BTCUSDT", "BUY", 0.5, 67796.0)
    before = len(br33.open_orders)
    br33.match_orders({"BTCUSDT": 67796.0})
    after = len(br33.open_orders)
    ok = (before == 1 and after == 0
          and abs(br33.positions["BTCUSDT"] - 0.5) < 1e-9)
    results.append(("撮合后挂单出簿、持仓进账（引擎读得到 have）", ok,
                    f"挂单 {before}->{after} 持仓={br33.positions['BTCUSDT']}"))

    # T7：actions 是定长 deque，装满后 len() 恒等于 maxlen。
    # 用「开始前的长度」切片会永久返回空 —— 动作流和盈亏账本一起断供。
    eng35, br35 = _make(unfilled=True)
    cap = eng35.actions.maxlen
    for i in range(cap + 10):
        eng35._record({"type": "NOISE", "symbol": "NOISE", "i": i})
    r41 = eng35.process([btc1])
    ok = (len(eng35.actions) == cap and len(r41["actions"]) >= 1
          and r41["actions"][0]["type"] == "ENTRY"
          and "_no" not in r41["actions"][0])
    results.append(("动作流装满上限后仍能取到本轮动作（不靠长度切片）", ok,
                    f"容量={cap} 当前={len(eng35.actions)} "
                    f"本轮={len(r41['actions'])} 类型="
                    f"{[a['type'] for a in r41['actions']]}"))

    # T8：按「事件」记账，手动平掉的不许补回来
    eng36, br36 = _make(unfilled=False)
    eng36.process([btc1])                       # 他开第一笔，我跟一份
    first = br36.positions.get("BTCUSDT", 0.0)
    br36.close_position("BTCUSDT")              # 用户手动平掉
    eng36.process([btc1])                       # 没有新事件，只跑 rebalance
    after_flat = br36.positions.get("BTCUSDT", 0.0)
    r43 = eng36.process([btc1, btc2])           # 他又开一笔（8.532 张）
    after_add = br36.positions.get("BTCUSDT", 0.0)
    # 只按「这一笔事件自己的份额」开，不补到累计目标：
    # 8.532 × (10000 / 300000) ≈ 0.284，而不是累计目标 0.494
    expect = btc2.qty * 10000.0 / 300000.0
    ok = (first > 0 and after_flat == 0
          and abs(after_add - expect) < 0.005
          and after_add < 0.49)
    results.append(("手动平仓后不补仓；他再开只按该笔事件的份额开", ok,
                    f"首份={first:.4f} 手动平后={after_flat:.4f} "
                    f"他再开后={after_add:.4f}（应≈{expect:.4f}，"
                    f"不是累计目标 0.494）"))

    # T9：手动撤单 —— 挂着的单撤掉后，账本要归零，后续能按目标重挂
    eng37, br37 = _make(unfilled=True)
    eng37.process([btc1])
    had = "BTCUSDT" in eng37.pending
    okc, _msg = eng37.cancel_entry("BTCUSDT")
    book_c = eng37._filled_of("BTCUSDT", "LONG")
    ok = had and okc and not eng37.pending and abs(book_c) < 1e-9
    results.append(("手动撤单：挂单出簿、账本归零（未成交）", ok,
                    f"撤销前有单={had} 撤销={okc} 账本={book_c}"))

    # T10：手动平仓 —— 平掉后 rebalance 不许补回，账本保持不变
    eng38, br38 = _make(unfilled=False)
    eng38.process([btc1])
    have = br38.positions.get("BTCUSDT", 0.0)
    book_b = eng38._filled_of("BTCUSDT", "LONG")
    okc, _m = eng38.close_manual("BTCUSDT")
    flat = br38.positions.get("BTCUSDT", 0.0)
    eng38.process([btc1])          # 只跑 rebalance，没有新事件
    stay = br38.positions.get("BTCUSDT", 0.0)
    ok = (have > 0 and okc and flat == 0 and stay == 0
          and abs(eng38._filled_of("BTCUSDT", "LONG") - book_b) < 1e-9)
    results.append(("手动全平：仓位归零后 rebalance 不补回", ok,
                    f"平前={have:.4f} 平后={flat:.4f} 再跑一轮={stay:.4f} "
                    f"账本={book_b:.4f}"))

    # T11：手动平一半 —— 只减仓，账本也不动
    eng39, br39 = _make(unfilled=False)
    eng39.process([btc1])
    h0 = br39.positions.get("BTCUSDT", 0.0)
    b0 = eng39._filled_of("BTCUSDT", "LONG")
    okh, _m2 = eng39.close_manual("BTCUSDT", ratio=0.5)
    h1 = br39.positions.get("BTCUSDT", 0.0)
    ok = (h0 > 0 and okh and 0 < h1 < h0
          and abs(eng39._filled_of("BTCUSDT", "LONG") - b0) < 1e-9)
    results.append(("手动平一半：持仓减半、账本不变（不触发补仓）", ok,
                    f"平前={h0:.4f} 平后={h1:.4f} 账本 {b0:.4f}"))

    # T12：市价追单 —— 撤限价单、按现价成交、账本仍是「目标量」
    eng40, br40 = _make(unfilled=True)
    eng40.process([btc1])
    want = eng40._filled_of("BTCUSDT", "LONG")
    had = "BTCUSDT" in eng40.pending
    br40.last_price["BTCUSDT"] = 68000.0
    okh, _m3 = eng40.chase_entry("BTCUSDT")
    pos = br40.positions.get("BTCUSDT", 0.0)
    book = eng40._filled_of("BTCUSDT", "LONG")
    eng40.process([btc1])          # rebalance 不应再补
    stay = br40.positions.get("BTCUSDT", 0.0)
    ok = (had and okh and not eng40.pending and pos > 0
          and abs(book - want) < 1e-9 and abs(stay - pos) < 1e-9)
    results.append(("市价追单：撤限价单、按现价成交、账本不多不少", ok,
                    f"原挂单={had} 原目标={want:.4f} 追后持仓={pos:.4f} "
                    f"账本={book:.4f} 再跑一轮={stay:.4f}"))

    # T13：带单员平仓只平「本程序账本」的量，账户里用户自己的仓不动
    eng41, br41 = _make(unfilled=False)
    eng41.process([btc1])
    mine41 = br41.positions.get("BTCUSDT", 0.0)
    user_extra = 5.0
    br41.positions["BTCUSDT"] = mine41 + user_extra     # 用户自己又开了 5 张
    r44 = eng41.process([btc1, btc_close])
    a44 = [a for a in r44["actions"] if a["type"] == "CLOSE_FOLLOW"][0]
    left41 = br41.positions.get("BTCUSDT", 0.0)
    ok = (mine41 > 0 and r44["closed"] == 1
          and abs(left41 - user_extra) < 0.01
          and abs(a44["close_qty"] - mine41) < 1e-6
          and abs(a44["unmanaged_qty"] - user_extra) < 0.01
          and abs(eng41._filled_of("BTCUSDT", "LONG")) < 1e-9)
    results.append(("用户自己开的仓不被跟随平仓带走", ok,
                    f"本程序={mine41:.4f} 用户另开={user_extra:.1f} "
                    f"平后剩余={left41:.4f} 本次平={a44['close_qty']:.4f} "
                    f"未托管={a44['unmanaged_qty']:.4f}"))

    # T14：账户里已有用户自己的仓，不能被当成「程序已经跟过」
    eng42, br42 = _make(unfilled=True)
    br42.positions["BTCUSDT"] = 5.0        # 用户自己开的，账本不认识
    eng42.process([btc1])
    pend42 = eng42.pending.get("BTCUSDT")
    book42 = eng42._filled_of("BTCUSDT", "LONG")
    ok = (pend42 is not None and book42 > 0.1
          and abs(book42 - pend42.qty) < 1e-9)
    results.append(("用户持仓不并进账本：该开多少还开多少", ok,
                    f"用户持有=5.0 程序账本={book42:.4f} "
                    f"挂单={getattr(pend42, 'qty', 0):.4f}"))

    # T15：部分平仓也只平账本比例，用户的仓按原样留着
    eng43, br43 = _make(unfilled=False)
    eng43.process([btc1])
    mine43 = br43.positions.get("BTCUSDT", 0.0)
    br43.positions["BTCUSDT"] = mine43 + user_extra
    half43 = Fill(ts="2026-11-13 21:38:50", action="CLOSE", side="LONG",
                  symbol="BTCUSDT", price=69984.80, qty=3.1525,
                  notional=220702.0)
    r46 = eng43.process([btc1, half43])
    left43 = br43.positions.get("BTCUSDT", 0.0)
    want43 = mine43 / 2.0 + user_extra
    ok = (r46["closed"] == 1 and abs(left43 - want43) < 0.01)
    results.append(("部分平仓按账本比例，用户那部分不受影响", ok,
                    f"本程序={mine43:.4f} 平一半 剩余={left43:.4f} "
                    f"（应≈{want43:.4f}）"))

    # T16：手动「全平」只平本程序管理的量，用户的仓留着
    eng44, br44 = _make(unfilled=False)
    eng44.process([btc1])
    mine44 = br44.positions.get("BTCUSDT", 0.0)
    br44.positions["BTCUSDT"] = mine44 + 3.0
    ok44, msg44 = eng44.close_manual("BTCUSDT", ratio=1.0)
    left44 = br44.positions.get("BTCUSDT", 0.0)
    # T17：账本为 0（本程序没跟过）时，手动平仓直接拒绝，不碰用户的仓
    eng45, br45 = _make(unfilled=False)
    br45.positions["ETHUSDT"] = 2.0
    ok45, msg45 = eng45.close_manual("ETHUSDT", ratio=1.0)
    ok = (ok44 and abs(left44 - 3.0) < 0.01
          and not ok45 and abs(br45.positions.get("ETHUSDT", 0.0) - 2.0) < 1e-9)
    results.append(("手动平仓只动本程序托管量，且拒绝平纯用户仓", ok,
                    f"全平后剩余={left44:.4f}（应≈3.0）｜"
                    f"无账本: {ok45} {msg45[:24]}"))

    # T17b：用户单独选中并二次确认后，账本外的仓也允许平；
    #       一键全平（不带 allow_unmanaged）仍保持上面的拒绝行为。
    eng45b, br45b = _make(unfilled=False)
    br45b.positions["ETHUSDT"] = 2.0
    ok45b, msg45b = eng45b.close_manual("ETHUSDT", ratio=1.0,
                                        allow_unmanaged=True)
    left45b = br45b.positions.get("ETHUSDT", 0.0)
    ok = (ok45b and abs(left45b) < 1e-9 and "手动仓" in msg45b)
    results.append(("确认后可平账本外仓位，自动路径默认仍拒绝", ok,
                    f"强制平={ok45b} 剩余={left45b:.6f} {msg45b[:30]}"))

    # T18：逐仓预算 —— 所有仓位保证金之和不超过预算，超了就缩量
    eng46, br46 = _make(unfilled=False)
    eng46.rule.margin_type = "ISOLATED"
    eng46.margin_budget = 5.0            # 5 U 预算 × 20x = 最多 100 U 名义
    eng46.process([btc1])
    q46 = br46.positions.get("BTCUSDT", 0.0)
    used46 = eng46.margin_used()
    # T19：预算为 0 时不限制（老行为）
    eng47, br47 = _make(unfilled=False)
    eng47.rule.margin_type = "ISOLATED"
    eng47.margin_budget = 0.0
    eng47.process([btc1])
    q47 = br47.positions.get("BTCUSDT", 0.0)
    # T20：预算已占满时新仓位不开，而不是超配
    eng48, br48 = _make(unfilled=True)
    eng48.rule.margin_type = "ISOLATED"
    eng48.margin_budget = 0.5
    br48.positions["BTCUSDT"] = 1.0      # 已有 1 张 ≈ 3400 U 保证金，远超预算
    br48.entry["BTCUSDT"] = 68000.0
    eng48._set_filled("BTCUSDT", "LONG", 1.0)
    eng48.process([_fill("OPEN", "2026-11-13 14:10:00", symbol="ETHUSDT")])
    ok = (0 < q46 < q47 and used46 <= 5.0 + 1e-6
          and abs(q47 - 0.21) < 0.01
          and not any(p2.symbol == "ETHUSDT" for p2 in eng48.pending.values()))
    results.append(("逐仓预算：保证金超预算就缩量/不开，预算 0 不限制", ok,
                    f"预算5U→{q46:.6f}张(占{used46:.2f}U) 无预算→{q47:.4f}张 "
                    f"已占满时ETH挂单="
                    f"{[p2.symbol for p2 in eng48.pending.values()]}"))

    # T21：同一轮开多个品种时，保证金总和（= 同时爆仓的总亏损）不许超预算。
    # 这是「带单员一次开好几个品种」的常态场景，也是最容易漏的地方：
    # 每笔各自算预算、互相看不见，就会各开满 → N 倍。
    eng49, br49 = _make(unfilled=False)
    eng49.rule.margin_type = "ISOLATED"
    eng49.margin_budget = 20.0
    f1 = _fill("OPEN", "2026-11-13 14:00:00", symbol="BTCUSDT")
    f2 = _fill("OPEN", "2026-11-13 14:01:00", symbol="ETHUSDT")
    f3 = _fill("OPEN", "2026-11-13 14:02:00", symbol="ZECUSDT")
    eng49.process([f1, f2, f3])
    used49 = eng49.margin_used()
    opened49 = len(br49.positions)
    ok = (used49 > 0 and used49 <= 20.0 + 1e-6)
    results.append(("同轮多品种：保证金总和（同时爆仓亏损）不超预算", ok,
                    f"预算 20U → 实际占用 {used49:.2f}U、开出 {opened49} 个品种"))

    # T22：距爆仓太近 → 主动平掉**托管份额**，用户自己的仓保留；
    #      平完在带单员归零之前不许 rebalance 补回来。
    eng50, br50 = _make(unfilled=False)
    eng50.rule.margin_type = "ISOLATED"
    eng50.liq_guard_pct = 10.0
    eng50.process([btc1])
    mine50 = br50.positions.get("BTCUSDT", 0.0)
    br50.positions["BTCUSDT"] = mine50 + 3.0     # 用户自己又开了 3 张
    br50.entry["BTCUSDT"] = 68000.0
    killed50 = eng50.guard_liquidation(marks={"BTCUSDT": 65000.0})
    left50 = br50.positions.get("BTCUSDT", 0.0)
    blocked50 = ("BTCUSDT", "LONG") in eng50._liq_blocked
    eng50.process([btc1])                        # 带单员还持着，不能补回
    after50 = br50.positions.get("BTCUSDT", 0.0)
    eng50.process([btc1, btc_close])             # 带单员归零 → 解锁
    unlocked50 = ("BTCUSDT", "LONG") not in eng50._liq_blocked
    ok = (killed50 == ["BTCUSDT"] and abs(left50 - 3.0) < 0.01 and blocked50
          and abs(after50 - 3.0) < 0.01 and unlocked50)
    results.append(("爆仓保护：只平托管份额、用户仓保留、不补回、归零解锁", ok,
                    f"平掉={killed50} 剩余={left50:.4f}(应3.0) 锁定={blocked50} "
                    f"下轮={after50:.4f} 解锁={unlocked50}"))

    # T23：距爆仓还远时不动任何仓位
    eng51, br51 = _make(unfilled=False)
    eng51.rule.margin_type = "ISOLATED"
    eng51.liq_guard_pct = 10.0
    eng51.process([btc1])
    br51.entry["BTCUSDT"] = 68000.0
    n51 = len(eng51.guard_liquidation(marks={"BTCUSDT": 68000.0}))
    ok = (n51 == 0 and br51.positions.get("BTCUSDT", 0.0) > 0
          and not eng51._liq_blocked)
    results.append(("爆仓保护：距爆仓足够远时不动仓位", ok,
                    f"平掉={n51} 持仓={br51.positions.get('BTCUSDT', 0):.4f}"))

    # T24：全仓 —— 累计亏损达到份额就全部退出（份额隔离靠主动止损）
    eng52, br52 = _make(unfilled=False)
    eng52.rule.margin_type = "CROSSED"
    eng52.margin_budget = 20.0
    eng52.liq_guard_pct = 90.0
    eng52.process([btc1])
    have52 = br52.positions.get("BTCUSDT", 0.0)
    # MemoryBroker 不产生浮盈（unrealized_pnl 给 None），这里显式喂一个
    # 亏损超过份额的持仓快照
    pos52 = [{"symbol": "BTCUSDT", "side": "LONG", "quantity": have52,
              "entry_price": 68000.0, "unrealized_pnl": -25.0, "leverage": 20}]
    killed52 = eng52.guard_loss(positions=pos52)
    left52 = br52.positions.get("BTCUSDT", 0.0)
    # 亏损没到线时不动
    eng53, br53 = _make(unfilled=False)
    eng53.rule.margin_type = "CROSSED"
    eng53.margin_budget = 20.0
    eng53.liq_guard_pct = 90.0
    eng53.process([btc1])
    have53 = br53.positions.get("BTCUSDT", 0.0)
    pos53 = [{"symbol": "BTCUSDT", "side": "LONG", "quantity": have53,
              "entry_price": 68000.0, "unrealized_pnl": -5.0, "leverage": 20}]
    killed53 = eng53.guard_loss(positions=pos53)
    ok = (have52 > 0 and killed52 == ["BTCUSDT"] and left52 == 0
          and killed53 == [] and br53.positions.get("BTCUSDT", 0.0) > 0)
    results.append(("全仓亏损止损：亏到份额就清仓，没到不动", ok,
                    f"亏25U(份额20)→平{killed52} 剩{left52:.4f}；"
                    f"亏5U→平{killed53}"))

    # T25：follow=False 只监控 —— signals 照常产出（供播报），但不开仓、
    # 不止损、不对账补单。用于止损后「只看不做」。
    eng54, br54 = _make(unfilled=False)
    r54 = eng54.process([btc1], lead_balance=300000.0, follow=False)
    ok = (r54.get("opened", 0) == 0
          and len(r54.get("signals", [])) >= 1
          and br54.positions.get("BTCUSDT", 0.0) == 0)
    results.append(("只监控 follow=False：产出 signals 但不下任何单", ok,
                    f"opened={r54.get('opened')} "
                    f"signals={len(r54.get('signals', []))} "
                    f"pos={br54.positions.get('BTCUSDT', 0):.4f}"))

    # T26：_unsee 后陈旧条目不得卡死 seen 的 TTL 淘汰。旧实现里队头一旦
    # 被 _unsee 删了 seen，while 条件 now-now=0 立即停，后面全部过期条目
    # 再也清不掉（seen 无界增长）。构造：队头陈旧 + 队尾真过期，drain 后
    # 应把真过期的清掉。
    eng55, _ = _make(unfilled=False)
    old_t = time.monotonic() - 99999.0
    eng55.seen["GONE"] = old_t            # 会被 _unsee 删掉，但留在 deque 队头
    eng55._seen_order.append("GONE")
    eng55.seen["EXPIRED"] = old_t
    eng55._seen_order.append("EXPIRED")
    eng55._unsee("GONE")
    eng55.drain([])                        # 空批次只跑 TTL 淘汰
    ok = "EXPIRED" not in eng55.seen and "GONE" not in eng55.seen
    results.append(("_unsee 后 TTL 淘汰不卡死：过期条目仍被清理", ok,
                    f"seen_after={list(eng55.seen)}"))

    # T27：止损锁 + 只监控状态持久化。止损后关掉跟单、重启复用同一 store，
    # 必须恢复出「锁仍在、跟单仍关」，否则重启会把刚止损的仓位又开回来。
    import tempfile
    with tempfile.TemporaryDirectory() as _d6:
        _pid6 = "1234567890123456789"
        sA = StateStore(Path(_d6) / "state.db")
        sA.set("lead_portfolio_id", _pid6)   # 让 engA 的 _restore 走「同一人」
        engA, _ = _make(unfilled=False, store=sA, portfolio_id=_pid6)
        engA._liq_blocked.add(("BTCUSDT", "LONG"))
        engA._save_liq_blocked()
        engA.set_follow_enabled(False)
        sA.close()
        sB = StateStore(Path(_d6) / "state.db")
        engB, _ = _make(unfilled=False, store=sB, portfolio_id=_pid6)
        ok = (("BTCUSDT", "LONG") in engB._liq_blocked
              and engB.follow_enabled is False)
        results.append(("止损锁与只监控跨重启持久化", ok,
                        f"lock={engB._liq_blocked} follow={engB.follow_enabled}"))
        sB.close()

    # T28：部分成交 + 加仓只扣回未成交部分。旧挂单 0.21 张、已成交 0.10
    # （持仓从 0 涨到 0.10），本轮加仓撤旧单后账本只应扣回 0.11，留下
    # 已成交的 0.10；旧实现全额扣回 0.21 会让新单和已成交 0.10 叠加超配。
    eng56, br56 = _make(unfilled=False, fail_orders=True)
    eng56._set_filled("BTCUSDT", "LONG", 0.21)   # 上轮挂单登记的账本量
    eng56._pos_seen["BTCUSDT"] = 0.0              # 上轮读数：还没成交
    br56.positions["BTCUSDT"] = 0.10              # 本轮：已部分成交 0.10
    eng56.pending["BTCUSDT"] = PendingOrder(
        symbol="BTCUSDT", order_id=987654321, side="BUY",
        qty=0.21, limit=68000.0, leverage=20, created_at=time.monotonic(),
        source_key="x")
    add_fill = Fill(ts="2026-11-13 14:02:00", action="OPEN", side="LONG",
                    symbol="BTCUSDT", price=68000.0, qty=0.284,
                    notional=68000.0 * 0.284)
    eng56._open(add_fill, lead_notional=68000.0 * 0.494,
                lead_avg_price=68000.0)
    # 扣回后账本应约为 0.10（已成交部分），不是 0（全额扣光）。
    book_after = eng56._filled_of("BTCUSDT", "LONG")
    ok = abs(book_after - 0.10) < 1e-6
    results.append(("部分成交加仓只扣回未成交部分（账本保留已成交）", ok,
                    f"book_after={book_after:.4f} (期望≈0.10)"))

    # T29：挂单查询失败（网络抖动/限流）时 reconcile 不得销账。
    # 真实交易所 _request 失败返回 None，get_open_orders(strict=True) 也应
    # 返回 None；旧实现把 None 当空列表，把还挂着的单误判消失而删除。
    eng57, br57 = _make(unfilled=False)
    eng57._set_filled("BTCUSDT", "LONG", 0.5)
    eng57.pending["BTCUSDT"] = PendingOrder(
        symbol="BTCUSDT", order_id=111, side="BUY", qty=0.5,
        limit=68000.0, leverage=20, created_at=time.monotonic(),
        source_key="x")
    br57.get_open_orders = lambda *a, **k: None     # 模拟查询失败
    eng57.reconcile()
    ok = ("BTCUSDT" in eng57.pending
          and abs(eng57._filled_of("BTCUSDT", "LONG") - 0.5) < 1e-9)
    results.append(("挂单查询失败不销账：pending 与账本都保留", ok,
                    f"pending={'BTCUSDT' in eng57.pending} "
                    f"book={eng57._filled_of('BTCUSDT','LONG'):.4f}"))

    # T30：带单员「没平掉的已有仓位」（开仓在跟单起点之前、我方还没跟）
    # 必须被 rebalance 补开。以前 rebalance 无条件跳过起点前的批次，导致
    # 存量仓位只在基线轮跟一次；基线轮之后才有的存量（或那轮没跟到的）
    # 永远不开 ——「他没平掉的仓位不开」。
    eng58, br58 = _make(unfilled=False)
    eng58.rule.rebalance = True          # _make 默认关补差，这里显式打开
    old_open = Fill(ts="2026-11-01 10:00:00", action="OPEN", side="LONG",
                    symbol="BTCUSDT", price=60000.0, qty=2.0,
                    notional=120000.0)
    # 起点设在 11-02：这笔 11-01 的开仓属于「已有未平仓位」。
    eng58.follow_start_wall = eng58._stamp("2026-11-02 00:00:00")
    eng58.needs_baseline = False
    eng58.process([old_open], lead_balance=300000.0, marks={})
    ok = ("BTCUSDT" in eng58.pending
          and any(a.get("type") == "ENTRY" for a in eng58.actions))
    results.append(("存量未平仓位被 rebalance 补开（不再只在基线轮）", ok,
                    f"pending={list(eng58.pending.keys())} "
                    f"has_entry={any(a.get('type')=='ENTRY' for a in eng58.actions)}"))

    # T31：模拟仓 snapshot/restore 往返 —— 重启后持仓/均价/挂单要能恢复，
    # 否则 engine 的账本恢复了、broker 却空仓（用户报的「模拟单重启就没了」）。
    br59 = MemoryBroker(unfilled=False, auto_fill=False)
    br59.positions["BTCUSDT"] = 0.15
    br59.entry["BTCUSDT"] = 64000.0
    br59.last_price["BTCUSDT"] = 64500.0
    br59.open_orders.append({"order_id": 7, "symbol": "ETHUSDT",
                             "side": "BUY", "type": "LIMIT",
                             "price": 3000.0, "quantity": 2.0,
                             "client_order_id": "copy_test"})
    snap59 = br59.snapshot()
    br60 = MemoryBroker(unfilled=False, auto_fill=False)
    br60.restore(snap59)
    ok = (br60.positions.get("BTCUSDT") == 0.15
          and br60.entry.get("BTCUSDT") == 64000.0
          and len(br60.open_orders) == 1
          and br60.open_orders[0]["symbol"] == "ETHUSDT")
    results.append(("模拟仓持仓/挂单 snapshot→restore 往返", ok,
                    f"pos={br60.positions} orders={len(br60.open_orders)}"))

    # T32：dry-run 追单时若该品种还没标记价（last_price=0），也必须用原挂单
    # 限价兜底成交建仓。旧实现只记调用不改持仓，账本却加了 —— 概览/成交表
    # 全看不到，用户以为「追单没反应」。
    br61 = MemoryBroker(unfilled=False, auto_fill=False)   # last_price 空
    from better_executor import BetterPriceExecutor as _BPE
    ex61 = _BPE(
        br61, None, None, dry_run=False, improve_pct=0.003,
        slippage_tol_pct=0.003, better_price_enabled=True)
    eng61 = CopyEngine(ex61, Rule(lead_balance=300000.0, my_equity=10000.0))
    eng61.pending["BTCUSDT"] = PendingOrder(
        symbol="BTCUSDT", order_id=3, side="BUY", qty=0.5,
        limit=64000.0, leverage=20, created_at=time.monotonic(), source_key="x")
    chase_ok, _ = eng61.chase_entry("BTCUSDT")
    ok = (chase_ok and abs(br61.positions.get("BTCUSDT", 0) - 0.5) < 1e-9
          and abs(eng61._filled_of("BTCUSDT", "LONG") - 0.5) < 1e-9)
    results.append(("dry-run 无标记价时追单仍能建仓（限价兜底）", ok,
                    f"pos={br61.positions} book={eng61.filled}"))

    # T33：库里残留「示例默认 ID」不算换人 —— 否则真实 ID 的账本/持仓每次
    # 启动都被清空，rebalance 重新挂单（用户报的「成交了重启又重新挂单」）。
    import tempfile as _tf
    _d = _tf.mkdtemp()
    from state_store import StateStore as _SS
    s62 = _SS(str(Path(_d) / "s.db"))
    s62.set("lead_portfolio_id", EXAMPLE_PORTFOLIO_ID)
    s62.set("filled_json", json.dumps({"BTCUSDT|SHORT": 0.082}))
    s62.set("last_run_wall", str(time.time() - 60))
    br62 = MemoryBroker(unfilled=False, auto_fill=False)
    ex62 = _BPE(br62, None, None, dry_run=False, improve_pct=0.003,
                slippage_tol_pct=0.003, better_price_enabled=True)
    # 用一个「真实格式但非示例」的假 ID：仓库里不能出现任何真实 portfolioId。
    _real_pid = "9990001112223334445"
    eng62 = CopyEngine(ex62, Rule(lead_balance=300000.0, my_equity=10000.0),
                       store=s62, portfolio_id=_real_pid)
    ok = (abs(eng62._filled_of("BTCUSDT", "SHORT") - 0.082) < 1e-9
          and not eng62.needs_baseline
          and s62.get("lead_portfolio_id") == _real_pid)
    results.append(("示例默认ID不算换人：账本保留且ID被纠正", ok,
                    f"book={eng62.filled} baseline={eng62.needs_baseline} "
                    f"pid={s62.get('lead_portfolio_id')}"))

    for name, ok, detail in results:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    passed = sum(1 for _, ok, _ in results if ok)
    print(f"copy_engine selftest: {passed}/{len(results)} PASS")
    return 0 if passed == len(results) else 1
