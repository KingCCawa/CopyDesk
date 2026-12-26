"""轻量化运行时中英翻译层。

设计取舍：
- 不改业务代码里的中文字符串（ gui.py 有 800+ 处，其中大量是 f-string 片段和
  动态日志，逐处改 t() 风险高且违背最小改动）。
- 改为遍历已构建的控件，把文本按词典映射成英文；首次翻译前把原文存进 Qt
  property，切回中文时从 property 恢复。
- 动态表格（成交/持仓/挂单/播报）在渲染后由事件泵重新应用翻译。
"""
from __future__ import annotations

import time
import re
from ui.english import LABELS, TEMPLATES

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QLabel, QLineEdit, QCheckBox, QPushButton, QTabWidget,
    QTableWidget, QTextEdit, QWidget,
)

# 当前语言：zh / en
_lang = "zh"

# 精确整句/标签映射（优先匹配）。键是界面上的中文原文。
TEXT: dict[str, str] = {
    "跟单倍数须为 0.1–10×，步长 0.1×。": "Choose 0.1–10× in steps of 0.1×.",
    "缩小目标仓位。低于最小下单量时跳过。": "Smaller target. Orders below the minimum are skipped.",
    "缩小倍数不会自动撤单或缩减已有仓位。": "Lowering the multiplier leaves pending orders and existing positions in place.",
    "OKX 当前限额不支持 0.1–10× 跟单。": "Current OKX limits do not support the 0.1–10× range.",
    "只读查询完成，未更改跟单设置。": "Read complete. Copy settings unchanged.",
    "我的账户": "My account",
    "账户成交": "Account Fills",
    "筛选昵称或带单员代码": "Filter by name or trader code",
    "筛选合约": "Filter by contract",
    "刷新账户数据": "Refresh account",
    "累计跟单盈亏": "Total copy P&L",
    "今日盈亏": "Today’s P&L",
    "占用保证金": "Margin used",
    "保证金": "Margin",
    "币种": "Currency",
    "开始跟单时间": "Copying since",
    "带单员代码": "Trader code",
    "当前账户没有正在跟随的带单员": "No active copy relationships on this account",
    "成交时间": "Fill time",
    "买卖": "Side",
    "持仓方向": "Position",
    "成交价": "Fill price",
    "手续费": "Fee",
    "订单号": "Order ID",
    "最近 3 天没有返回永续合约成交": "No perpetual fills returned for the last 3 days",
    "操作时间": "Event time",
    "操作": "Action",
    "本次查询没有公开开平仓记录": "No public entries or exits returned",
    "查询失败，请重试": "Query failed. Refresh to retry.",
    "先在「账户验证」填写凭证，再点击「刷新账户数据」": "Enter credentials in Account Check, then click Refresh account.",
    "没有符合筛选条件的记录": "No matches",
    "当前跟单关系 · 只读": "Active copies · Read only",
    "全账户永续成交 · 只读": "All perpetual fills · Read only",
    "仅统计筛选中的当前跟单。不同币种不合计，缺失值显示为 —。时间为本地时间。": "Totals cover visible active copies. Currencies stay separate. A dash means unavailable. Times are local.",
    "带单员公开记录，可能延迟。按本地开平仓时间排列，不代表你的实际成交。": "Public trader events may be delayed. Times are local. See Account Fills for your executions.",
    "最近 3 天最多 100 笔，含手动交易，无法按带单员归属。成交时间为本地时间，手续费单列。": "Up to 100 fills in 3 days, including manual trades. Trader attribution unavailable. Local execution times. Fees shown separately.",
    "跟单关系异常，请在 OKX 核实": "Inconsistent copy data. Check OKX.",
    "成交记录异常，请在 OKX 核实": "Inconsistent fills. Check OKX.",
    "买入": "Buy",
    "卖出": "Sell",
    "净持仓": "Net",
    "各仓反向 1% 估亏": "Est. loss if each leg moves 1% against you",
    "高杠杆下，逐仓初始保证金缓冲更小。": "High leverage reduces the initial isolated margin buffer.",
    "提高杠杆可能放大受保证金限制的实际仓位。": "Higher leverage may allow larger orders when margin was limiting size.",
    "30–900 秒，从原始订单时间起算。过期后不再新开或自动补差。已有挂单、平仓不受此限制。": "30–900 seconds from the original order. Expired entries and top-ups are skipped. Existing orders and exits are unaffected.",
    "交易员当前仓位": "Trader positions",
    "仅本地撮合，绑定 API 后可切换环境。": "Local fills only. Connect an account to change modes.",
    "优先使用环境变量和系统代理，未配置时直连。": "Use environment or system proxy settings when available. Otherwise connect directly.",
    "保护状态": "Protection",
    "修改幅度不影响已有挂单。追单会撤单并按市价下单。": "Changes apply to new orders. Chasing cancels the limit order and submits a market order.",
    "停止跟单后仍可能有未成交委托。请检查挂单和交易所持仓。风控触发后，确认订单状态再手动恢复。程序退出后本地风控不再运行。": "Check open orders and positions after stopping. Verify orders before resetting a risk lock. Local controls stop when you quit.",
    "允许杠杆": "Leverage limit",
    "允许的最高杠杆": "Maximum leverage",
    "入场方式": "Entry method",
    "公开仓位可能隐藏或延迟。币数和名义金额仅换算标准 USDT 线性永续。": "Positions may be delayed or hidden. Asset amounts and notional values are estimates for standard linear USDT perpetuals only.",
    "切换带单员会尝试撤销原入场挂单并重建跟单记录。切换前请先核对当前持仓。": "Switching traders attempts to cancel entry orders and rebuilds your copy ledger. Review positions first.",
    "切换平台保留输入，退出程序清空凭证。模拟环境是否支持跟单以 OKX 返回为准。": "Switching tabs keeps credentials in memory. Exiting clears them. OKX determines demo availability.",
    "单品种上限": "Per-symbol limit",
    "单品种金额上限": "Per-symbol cap",
    "只订阅本账户。收到推送即核对持仓，带单员的公开订单仍按间隔同步。": "Subscribe to your own account for immediate position checks. Public trader orders still sync on a timer.",
    "后台持仓检查": "Position checks",
    "尚未同步": "Awaiting sync",
    "已实现净亏损": "Realized net loss",
    "币安网页 → 头像 → 账户 → API 管理 → 创建 API Key。启用代理时，请按实际出口 IP 核对访问白名单。凭证只写入本机 .env。": "Binance → Profile → Account → API Management → Create API. Check the IP allowlist if using a proxy. Credentials stay in the local .env file.",
    "开机自启只打开程序。启动后是否自动监控币安由下方选项决定。": "Auto-start opens CopyDesk. The next option controls whether Binance monitoring starts automatically.",
    "待确认委托": "Unconfirmed orders",
    "待重试撤单": "Cancel retries",
    "总金额上限": "Total exposure cap",
    "总额度不代表最大亏损。停止后须自行管理已有仓位。": "Allocation does not cap losses. Manage existing positions yourself after stopping.",
    "成交同步": "Fill sync",
    "按账户权益": "Use equity",
    "新增仓位限制": "Entry limits",
    "无": "None",
    "无委托锁": "No order lock",
    "日志保留条数，改动在下次启动生效。": "Log retention takes effect on next launch.",
    "暂无快照": "No snapshots",
    "更优幅度": "Price improvement",
    "未设置": "Unset",
    "未连接。使用模拟盘时可跳过此项。": "Disconnected. Skip this step for Simulation.",
    "条 · 最小 100": "rows · minimum 100",
    "模拟资金对账": "Simulation balances",
    "测试仅访问公开接口，不会提交账户凭证。保存后对后续请求生效。": "Only public endpoints are tested. No account credentials are sent. Save to apply settings to future requests.",
    "目标含全部可见仓位，账本含挂单预留。过期批次不补差，试算不下单。": "Targets include visible positions. The ledger reserves pending entries. Expired batches are skipped. Preview submits no orders.",
    "秒 · 最短 5 秒，重新启动监控后生效": "seconds · minimum 5 · restart monitoring to apply",
    "等待新订单  ·  首次同步的历史记录不计入统计  ·  订单时间不等于成交时间": "Waiting for new orders  ·  Initial history excluded  ·  Order time may differ from fill time",
    "等待首次同步。获取带单员流水和账户持仓后可逐项核对。": "Waiting for the first sync of trader activity and account positions.",
    "累计亏损达到管理额度的这一比例时触发保护。填 0 关闭。": "Protection triggers at this loss percentage of managed capital. Set to 0 to disable.",
    "若委托回执丢失，程序会暂停新增委托。可在风控中心查看待核实的订单号。": "Missing confirmations pause new orders. Check the order IDs in Risk Center.",
    "订单与同步": "Orders and sync",
    "试算本金": "Preview capital",
    "账户保护": "Account protection",
    "轮询待机": "Polling idle",
    "轮询间隔": "Poll interval",
    "还没有快照。开始监控后按「成交 / 权益变化 / 15 分钟锚点」记录；dry-run 与实盘分开存，切模式不会串数据。": "No snapshots yet. Monitoring records fills, equity changes and 15-minute checkpoints. Simulation and live data stay separate.",
    "退出程序会停止刷新，已开启的 OKX 官方跟单将继续。": "Quitting stops updates. OKX Copy Trading continues at the exchange.",
    "金额按 USDT 名义价值估算，包含已有仓位及挂单。金额填 0 表示不设此项限制。": "USDT notional includes existing positions and pending orders. Set an amount to 0 to disable that limit.",
    "间隔过短可能触发接口限流。请求失败时程序会延长重试间隔。": "Short intervals may trigger rate limits. Failed requests increase the retry delay.",
    "风险锁定方向": "Blocked sides",
    "实盘成交推送（WebSocket，断开时使用 REST）": "Live fills via WebSocket with REST fallback",
    "1年": "1Y",
    "30天": "30D",
    "7天": "7D",
    "90天": "90D",
    "保存设置": "Save settings",
    "保存限制": "Save limits",
    "撤销选中挂单": "Cancel selected",
    "更优价": "Better price",
    "查看对账  ›": "Reconcile  ›",
    "查看挂单": "Open orders",
    "查看风控中心": "Risk Center",
    "测试连接": "Test connection",
    "滑点容差": "Slippage",
    "设置风险限制": "Set risk limits",
    "例如 BTC-USDT-SWAP,ETH-USDT-SWAP": "Example BTC-USDT-SWAP,ETH-USDT-SWAP",
    "仅直连": "Direct only",
    "仅系统代理": "System proxy only",
    "自动选择": "Automatic",
    "自定义代理": "Custom proxy",
    "合约": "Contract",
    "已实现": "Realized",
    "已挂秒": "Age (s)",
    "币数": "Quantity",
    "平仓价": "Exit price",
    "张数": "Contracts",
    "状态": "Status",
    "无法保存语言设置，请检查配置文件。": "Could not save language. Check the configuration file.",
    "最近 100 条平仓记录，部分字段可能未公开。": "Up to 100 recent exits. Some fields may be private.",
    "关闭窗口或停止币安跟单不会停止 OKX 官方跟单。币安风控不覆盖 OKX。": "OKX copying continues if you quit or stop Binance. Binance limits do not apply to OKX.",
    "实盘使用真实资金。关闭窗口或停止币安跟单不会停止 OKX 官方跟单。币安风控不覆盖 OKX。": "Live orders use real funds. OKX copying continues if you quit or stop Binance. Binance limits do not apply to OKX.",
    "读取系统或环境代理。没有代理时停止请求。": "Requires a system or environment proxy. Requests stop if none is available.",
    "支持 HTTP、HTTPS、SOCKS5。代理失败时不会切换直连。": "HTTP, HTTPS and SOCKS5. No direct fallback if the proxy fails.",
    "忽略系统代理。操作系统的 TUN 路由仍可能生效。": "Ignores system proxies. OS-level TUN routes may still apply.",
    "正在测试公开接口…": "Testing public endpoints…",
    "设置已保存": "Settings saved",
    "设置已保存，带单员 ID 需单独应用": "Settings saved. Apply the trader ID separately.",
    "切换环境后请重新验证": "Verify again after changing the environment.",
    "尚未更改交易所跟单关系": "Exchange copy settings unchanged",
    "正在请求 OKX…": "Contacting OKX…",
    "凭证已清空，交易所跟单关系未变更": "Credentials cleared. OKX copy settings unchanged.",
    "仅监控": "Monitoring only",
    "等待查询": "Ready to query",
    "币安 · Ctrl+1 至 Ctrl+7": "Binance · Ctrl+1 to Ctrl+7",
    "风控中心": "Risk Center",
    "交易": "Trading",
    "管理": "Manage",
    "跟单参数": "Copy settings",
    "交易接入": "Account",
    "网络代理": "Network",
    "风控限制": "Limits",
    "偏好设置": "General",
    "账户净值  (USDT)": "Equity  (USDT)",
    "启动前核对": "Review copy settings",
    "确认启动本地模拟跟单": "Confirm simulated copying",
    "确认启动实盘跟单": "Confirm live copying",
    "确认启动测试网跟单": "Confirm testnet copying",
    "执行环境": "Environment",
    "本轮资金基数": "Capital basis",
    "单品种名义上限": "Notional per symbol",
    "总名义上限": "Total notional",
    "未设上限": "No limit",
    "未成交入场单": "Pending entries",
    "开启": "On",
    "关闭": "Off",
    "返回": "Back",
    "确认启动": "Start copying",
    "确认实盘跟单": "Start live copying",
    "将使用真实资金下单。": "Orders use real funds.",
    "将向测试网提交委托。": "Orders go to the testnet.",
    "只在本机模拟撮合。": "Orders are simulated locally.",
    "首次同步可能跟随有效期内的未平仓位。": "The first sync may copy unexpired open positions.",
    "本次确认会解除已有风控锁。": "Confirming resets existing risk locks.",
    "笔平仓待处理，恢复跟单后将重新核实并执行。": "pending exits will be checked and processed on resume.",
    "有未平余量。恢复跟单后，符合条件的全平余量会自动补平一次。": "Eligible remaining quantities get one more exit attempt on resume.",
    "止损品种暂停加仓。减仓前会撤销止损，剩余仓位需重新设置保护。": "Symbols with stops cannot add size. Reductions cancel the stop. Reapply protection to remaining positions.",
    "停止跟单后，已有仓位和挂单仍可能保留。": "Positions and orders may remain after stopping.",
    "低于目标": "Below target",
    "高于目标": "Above target",
    "不足一步": "Below one lot",
    "账本外持仓": "Unmanaged",
    "持仓有差异": "Position mismatch",
    "一致": "Matched",
    "数据不足": "Missing data",
    "跟单倍数": "Copy multiplier",
    "倍数放大等比目标仓位，不自动提高杠杆。": "Scales proportional size. Leverage stays fixed.",
    "目标总敞口": "Gross exposure",
    "预计保证金": "Est. margin",
    "按资金基数最多约": "Est. maximum multiplier",
    "保证金不足时缩量或跳过。": "Low margin reduces or skips entries.",
    "仓位放大，盈亏也会放大。": "Larger positions amplify gains and losses.",
    "倍数会放大开仓和补差目标，保证金不足时缩量或跳过。已有挂单不会自动调整。": "The multiplier increases entry and catch-up targets. Low margin reduces or skips orders. Existing orders are unchanged.",
    "跟单倍数有变更，请保存并重新同步。": "Multiplier changed. Save and sync again.",
    "止损线": "Stop loss",
    "交易所止损…": "Exchange stop…",
    "管理交易所止损": "Manage exchange stops",
    "待核实委托、平仓余量与交易所止损": "Unconfirmed orders, remaining exits and stops",
    "处理平仓余量…": "Review remaining exits…",
    "止损品种暂停加仓": "No additions on protected symbols",
    "止损失效 · 暂停加仓": "Stop inactive · Additions paused",
    "确认解除限制…": "Review entry block…",
    "核实未提交…": "Check missing order…",
    "待平仓品种暂停入场": "Entries paused on symbols with pending exits",
    "平仓待处理": "Exit pending",
    "托管成交待核实": "Managed fills unverified",
    "重新核对成交…": "Recheck fills…",
    "成交待核实": "Fills unverified",
    "收起参数": "Hide panel",
    "展开参数": "Show panel",
    "当前持仓": "Positions",
    "区间盈亏": "Period P&L",
    "带单员余额  (USDT)": "Trader balance  (USDT)",
    "模拟盘": "Simulation",
    "●   已暂停": "●   Paused",
    "●   仅监控": "●   Monitoring",
    "●   跟单中": "●   Copying",
    "●   账户未同步": "●   Account not synced",
    "●   风控锁定": "●   Risk lock",
    "●   委托待核实": "●   Order unconfirmed",
    "●   跟单已开 · 待轮询": "●   Copy on · Polling off",
    "全平操作包括表内手动仓位。": "Includes manual positions shown here.",
    "暂无成交事件 · 点击「强制刷新」取数": "No fills yet. Click Refresh.",
    "入场挂单": "Entries",
    "待核实": "Unconfirmed",
    "自动": "Auto",
    # ---- 主导航 / 页签 ----
    "跟单盈亏": "Copy P&L",
    "操作播报": "Activity Feed",
    "成交事件": "Trade Events",
    "未成交挂单": "Open Orders",
    "事件日志": "Event Log",
    "运行配置": "Settings",
    "概览": "Overview",
    "交易员仓位": "Trader Positions",
    "仓位对账": "Position Recon",
    "CopyDesk": "CopyDesk",
    "币安": "Binance",
    "币安带单员": "Binance Lead Trader",
    "币安合约账户": "Binance Futures Account",
    "币安跟单参数": "Binance Settings",
    "验证环境": "Verify on",
    "币安测试网": "Binance Testnet",
    "币安实盘": "Binance Live",
    "选择带单员": "Select Trader",
    "应用带单员": "Apply Trader",
    "从榜单选择": "Browse Traders",
    "粘贴带单链接或数字 ID": "Paste trader link or ID",
    "尚未设置带单员": "No trader selected",
    "仅验证连接，不会启动跟单。": "Verifies the account without starting copy trading.",
    "从榜单按昵称搜索，或粘贴币安合约带单主页链接、数字 ID。模拟盘无需绑定账户。":
        "Search by name or paste a Binance Futures trader link or ID. Simulation requires no API key.",
    "当前带单": "Open Positions",
    "历史平仓": "Closed Positions",
    "OKX 官方跟单": "Copy Trading",
    "选择带单员或粘贴链接，点击「查询仓位」": "Select a trader or paste a link, then click Get Positions.",
    "点击「查询仓位」获取当前带单员的数据": "Click Get Positions to load this trader.",
    "本次查询没有返回当前仓位": "No open positions returned",
    "本次查询没有返回已平仓记录": "No closed positions returned",
    "正在查询币安公开带单员…": "Loading public Binance traders…",
    "没有匹配的公开带单员": "No matching public traders",
    "暂无持仓": "No open positions",
    "当前环境暂无本机流水": "No local fills for this environment",
    "当前没有差异": "Positions match",
    "暂无可对账仓位": "No positions to reconcile",
    "暂无记录": "No records",
    "暂无净值记录": "No equity history",
    "设置带单员并开始监控后，这里将显示账户净值变化。": "Select a trader and start monitoring to see your equity history.",
    "开仓时间": "Opened",
    "平仓时间": "Closed",
    "输入昵称搜索，留空查看公开榜单": "Search by nickname or leave blank to browse traders",
    "搜索": "Search",
    "昵称": "Nickname",
    "跟单人数": "Copiers",
    "按管理规模排序。选择后需另行点击「应用带单员」。": "Sorted by assets under management. Click Apply Trader to confirm your choice.",
    "上一页": "Previous",
    "下一页": "Next",
    "填入 ID": "Use ID",
    "已填入候选 ID，点击「应用带单员」后才会切换。": "ID filled in. Click Apply Trader to switch.",
    "账户或验证环境有变化，请重新连接。": "Account or environment changed. Connect again.",
    "CopyDesk · 币安带单员": "CopyDesk · Binance traders",
    "公开查询": "Public Data",
    "获取榜单": "Load Traders",
    "查询仓位": "Get Positions",
    "粘贴 OKX 带单链接或 uniqueCode": "OKX trader link or uniqueCode",
    "每 15 秒刷新": "Refresh 15s",
    "停止刷新": "Stop Refresh",
    "30 天胜率": "30D Win Rate",
    "当前仓位": "Open Positions",
    "信息不完整": "Incomplete",
    "已平仓样本": "Closed Trades",
    "账户验证": "Account Check",
    "OKX 模拟环境": "OKX Demo",
    "OKX 实盘 · 真实资金": "OKX Live · Real Funds",
    "核对跟单状态": "Check Copy Status",
    "清空凭证": "Clear Credentials",
    "固定金额": "Fixed amount",
    "按倍数跟单": "Order value multiplier",
    "全仓": "Cross",
    "逐仓": "Isolated",
    "跟随带单员保证金模式": "Match trader margin mode",
    "自选 USDT 永续": "Custom USDT perpetuals",
    "同步带单员合约": "Sync trader contracts",
    "跟随带单员平仓": "Close with trader",
    "手动管理仓位": "Manage manually",
    "立即市价平仓": "Close at market",
    "跟单方式": "Copy mode",
    "每单倍数 (×)": "Multiplier (×)",
    "每单倍数": "Multiplier",
    "保证金模式": "Margin mode",
    "合约范围": "Contracts",
    "单笔止盈 (%)": "Take profit (%)",
    "单笔止盈": "Take profit per order",
    "单笔止损 (%)": "Stop loss (%)",
    "单笔止损": "Stop loss per order",
    "可选 · %": "Optional · %",
    "触发总止损后": "At total stop loss",
    "载入现有设置": "Load current settings",
    "检查并修改跟单": "Review and update",
    "跟单设置": "Copy settings",
    "修改前": "Current settings",
    "修改后": "Proposed settings",
    "确认 OKX 操作": "Confirm OKX action",
    "输入完整带单员代码确认操作": "Enter the full trader code to confirm",
    "由交易所执行，退出软件后仍会继续跟单。": "OKX continues copying after you quit the app.",
    "停止跟单。已有仓位将保留，必须手动管理和平仓。": "Stop copying. You must manage and close existing positions manually.",
    "按订单价值计算，0.5 表示一半。范围 0.1–10×，受 OKX 限制，杠杆由交易所管理。": "0.5 copies half the order value. Range 0.1–10×, subject to OKX limits. OKX manages leverage.",
    "可能使用全仓保证金。": "Cross margin may be used.",
    "合约随带单员自动增减，不受手填列表限制。": "Contracts will change with the trader. Your custom list does not apply.",
    "触发后将市价平仓，可能有滑点。": "Market exits can incur slippage.",
    "暂时无法读取限额，仅可停止跟单。": "Limits unavailable. You can only stop copying.",
    "当前设置不完整或不受支持，请在 OKX 修改。": "Incomplete or unsupported settings. Edit them on OKX.",
    "参数已更改，请重新核对。": "Inputs changed. Check status again.",
    "已修改跟单设置": "Copy settings updated",
    "已启动交易所跟单": "Copying started on OKX",
    "已停止跟单，请手动管理已有仓位": "Copying stopped. Manage existing positions manually.",
    "请再次核对状态": "Check status again",
    "跟单参数没有变化": "No settings changed.",
    "请保留或修改已有单笔保护，移除保护请在 OKX 操作": "Keep or edit existing stops and targets. Remove them on OKX.",
    "原跟单标记无效": "Invalid order tag.",
    "不支持的 OKX 跟单参数": "Unsupported OKX setting.",
    "请填写不重复的 USDT 永续合约，多个用英文逗号分隔": "Enter unique USDT perpetual contracts separated by commas.",
    "请输入正数，最多保留 8 位小数": "Enter a positive number with up to 8 decimal places.",
    "缺少有效的正数": "A positive amount or exchange limit is required.",
    "OKX 跟单设置已变化，未发送修改请求，请重新核对": "Settings changed on OKX. No update sent. Check status again.",
    "跟单中": "Copying",
    "未跟单": "Not copying",
    "操作已取消，未发送请求": "Cancelled. No request sent.",
    "请先重新核对跟单状态": "Check copy status again first.",
    "核对结果已过期，请重新核对": "Check expired. Verify again.",
    "逐仓固定金额跟单": "Fixed Amount · Isolated",
    "每单金额 (USDT)": "Per order (USDT)",
    "每单金额": "Per Order",
    "总额度 (USDT)": "Total budget (USDT)",
    "总额度": "Total Budget",
    "总止损 (USDT)": "Total stop loss (USDT)",
    "总止损": "Total Stop Loss",
    "检查并启动跟单": "Review & Start",
    "停止跟单并保留仓位": "Stop Copying and Keep Positions",
    "请填写总止损金额": "Enter the total stop loss amount.",
    "当前未设置总止损，请填写后再提交。": "No total stop loss is set. Enter an amount before submitting.",
    "请选择带单员并核对账户": "Choose a trader and verify your account",
    "浏览公开带单员，无需 API Key": "Browse traders without an API key",
    "请先核对当前带单员的跟单状态": "Check the selected trader’s copy status first.",
    "播报提示音": "Alert Tone",
    "试听": "Play",
    "经典双音": "Two Notes",
    "玻璃风铃": "Chimes",
    "水滴": "Droplet",
    "木琴": "Marimba",
    "短脉冲": "Pulse",
    "暮色": "Dusk",
    "语言": "Language",
    "中文": "Chinese",
    "English": "English",

    # ---- 指标 ----
    "净值": "Net Value",
    "浮动盈亏": "Unrealized P&L",
    "已实现盈亏": "Realized P&L",
    "累计盈亏": "Total P&L",
    "收益率": "Return Rate",
    "最大回撤": "Max Drawdown",
    "带单员余额": "Trader Balance",
    "带单员盈亏": "Trader P&L",
    "带单员收益率": "Trader Return",
    "当前持仓浮盈": "Open Positions (Unrealized)",
    "本程序权益": "My Equity",
    "模拟资金": "Sim Capital",

    # ---- 表头：成交事件 ----
    "时间": "Time",
    "开/平": "Act",
    "方向": "Side",
    "品种": "Symbol",
    "均价": "Avg Price",
    "数量": "Qty",
    "名义 USDT": "Notional USDT",
    "应开 USDT": "Expected USDT",
    "实开 USDT": "Actual USDT",

    # ---- 表头：持仓 ----
    "开仓价": "Entry Price",
    "标记价": "Mark Price",
    "爆仓价": "Liq Price",
    "距爆仓": "To Liq",
    "爆仓亏损": "Liq Loss",
    "浮盈": "Unreal. P&L",

    # ---- 表头：历史开单 / 交易员仓位 ----
    "动作": "Action",
    "价格": "Price",
    "盈亏": "P&L",
    "开仓均价": "Avg Entry",
    "持仓名义": "Position Notional",
    "占余额": "% of Balance",

    # ---- 表头：挂单 ----
    "杠杆": "Leverage",
    "挂单时长": "Age",
    "价格模式": "Price Mode",
    "开仓": "Open",
    "平仓": "Close",
    "撤单": "Cancel",
    "多": "Long",
    "空": "Short",

    # ---- 按钮 ----
    "平选中": "Close Selected",
    "一键全平": "Close All",
    "部分平仓…": "Partial Close…",
    "市价追单": "Market Chase",
    "撤销": "Cancel Order",
    "重算": "Recalculate",
    "清空": "Reset",
    "按实盘权益": "Use Live Equity",
    "保存并连接": "Save & Connect",
    "开始监控": "Monitor",
    "停止监控": "Stop monitor",
    "检查并跟单": "Review & start",
    "同步一次": "Sync once",
    "启动后自动开始监控": "Start monitoring on launch",
    "暂无成交事件 · 点击「同步一次」取数": "No events yet. Click Sync once.",
    "首见延迟": "First seen",
    "创建到首见": "Order age",
    "更新到首见": "Update age",
    "中位数": "Median",
    "本轮取数": "Fetch",
    "收到至引擎": "To engine",
    "试算": "Preview",
    "应用模拟本金": "Apply capital",
    "开仓信号有效期（秒）": "Entry validity (s)",
    "开仓有效期": "Entry validity",
    "仓位差异": "Differences",
    "只看差异": "Differences only",
    "本机流水": "Local trades",
    "目标数量": "Target qty",
    "已跟账本": "Booked",
    "实际持仓": "Position",
    "目标差额": "Gap",
    "开始轮询": "Start Polling",
    "停止轮询": "Stop Polling",
    "开始跟单": "Start Following",
    "停止跟单": "Stop Following",
    "单次运行": "Run Once",
    "刷新": "Refresh",

    # ---- 设置卡片标题 / 复选 ----
    "运行方式": "Runtime",
    "执行模式": "Execution Mode",
    "带单员": "Trader",
    "额度设置": "Capital",
    "交易参数": "Trading",
    "外观": "Appearance",
    "开机自启": "Auto-start on login",
    "启动后自动开始轮询": "Auto start polling",
    "轮询期间阻止系统睡眠（允许息屏）": "Prevent sleep while polling (screen may turn off)",
    "每轮对账补差（漏单自愈）": "Reconcile each cycle (self-heal missed orders)",
    "绿涨红跌": "Green Up / Red Down",
    "红涨绿跌": "Red Up / Green Down",
    "深色模式": "Dark Mode",
    "浅色模式": "Light Mode",

    # ---- 周期下拉 ----
    "最近 7 天": "Last 7 Days",
    "最近 30 天": "Last 30 Days",
    "最近 90 天": "Last 90 Days",
    "最近 1 年": "Last Year",
    "全部": "All",
    "近 7 天": "7D",
    "近 30 天": "30D",
    "近 90 天": "90D",
    "近 1 年": "1Y",

    # ---- 状态 ----
    "未连接": "Not Connected",
    "未运行 · dry-run 本地模拟": "Idle · dry-run (local sim)",
    "已连接": "Connected",
    "连接中": "Connecting",
    "等待数据 · 点「单次运行」或开始轮询": "Waiting for data · Run Once or Start Polling",
    "等待数据 · 需要一次成功取数（带单员成交与余额）": "Waiting for data · need one successful fetch (trader trades + balance)",
    "等待数据 · 请先连接并检查账户": "Waiting for data · connect and verify account first",
    "已重算 · 净值与回撤从零重新记录": "Recalculated · net value and drawdown restarted from zero",
    "已清空 · 从零重新记录": "Cleared · recording from zero",

    # ---- 提示 / help ----
    "按成交历史重放得出（该交易员未公开实时持仓接口）。":
        "Derived from trade history (this trader does not expose a live positions API).",
    "平仓只影响本程序这一笔，不会影响带单员":
        "Closing affects only your own position, not the trader's",
    "改为按当前市价把同样数量追进去":
        "Chase: buy/sell the same quantity at the current market price",
    "先在挂单表里选一行再追单": "Select an order in the table first",
    "先在挂单表里选一行再撤": "Select an order in the table first",
    "先在持仓表里选一个品种再平": "Select a symbol in the positions table first",
    "当前没有持仓": "No open positions",
    "模拟盘 · 不入实盘账": "Simulated · not recorded to live account",
    "测试网": "Testnet",
    "实盘": "Live",

    # ---- 日志常见短语（作为整句的一部分，运行时按词替换兜底）----
    "取数失败": "fetch failed",
    "轮询已启动": "polling started",
    "轮询已停止": "polling stopped",
    "执行模式切换": "execution mode switched",
    "本地模拟（不下单）": "local simulation (no real orders)",
    "市价追单": "market chase",
    "模拟撮合成交": "simulated fill",
    "跟进结果": "follow result",
    "已跟账本": "Booked",
    "对账补差": "reconcile gap",
    "挂单对账": "order reconciliation",
    "开仓跟随": "follow open",
    "平仓跟随": "follow close",
    "跳过超龄开仓信号": "skipped stale open signal",
    "无法切到逐仓": "cannot switch to isolated margin",
    "逐仓预算不足": "isolated margin budget insufficient",
    "跟单目标": "follow target",
    "模拟本金改为": "sim capital changed to",
    "已切换": "switched to",
    "模式": "mode",

    # ---- 设置页：全部 UI 可见文案（整句精确翻译，避免词级切碎）----
    "参数": "Parameters",
    "下单杠杆": "Order Leverage",
    "挂单价": "Order Price",
    "止盈价": "Take Profit",
    "止损价": "Stop Loss",
    "抓数频率": "Fetch Interval",
    "声音提示": "Sound Alert",
    "事件日志": "Event Log",
    "本地模拟": "Local Simulation",
    "涨跌配色": "Price Colors",
    "界面语言": "Interface Language",
    "入场挂单 ": "Entry order ",
    "显示": "Show",
    "保存": "Save",
    "保存配置": "Save Config",
    "强制刷新": "Force Refresh",
    "清空日志": "Clear Log",
    "清空播报": "Clear Feed",
    "添加 API Key": "Add API Key",
    "连接中… 正在校准时钟并校验权限": "Connecting… syncing clock and verifying permissions",
    "未连接 — 填入 Key 后点「保存并连接」。": "Not Connected — enter Key then click Save & Connect",
    "请先在「运行配置 → 添加 API Key」绑定 API Key / Secret 并点「保存并连接」":
        "First bind API Key / Secret in Settings → Add API Key, then click Save & Connect",
    "请先在「运行配置」填写带单员 ID（带单本链接里的纯数字）":
        "First enter the trader ID in Settings (the numeric ID from the copy-trade link)",
    "请先完成初始配置（API Key 绑定 + 带单员 ID），配置好后即可点「开始轮询」":
        "Complete initial setup (API Key + trader ID) first, then click Start Polling",
    "配置就绪 · 点「开始轮询」即可开始跟单":
        "Config ready · click Start Polling to begin copying",
    "未就绪 · ": "Not ready · ",
    "配置未就绪：切到「运行配置」页，状态栏和日志都给出指引。":
        "Config not ready: go to Settings; the status bar and log show guidance.",
    "配置刚变就绪时提示一次，告诉用户现在可以点「开始轮询」。":
        "Prompt once when config becomes ready, telling the user they can now click Start Polling.",
    "未填 API Key / Secret": "API Key / Secret not filled",
    "未填 API Key / Secret。扫码登录和 Cookie 都不能下单。":
        "API Key / Secret not filled. QR login and cookies cannot place orders.",
    "币安网页 → 头像 → 账户 → API 管理 → 创建 API Key。权限勾「允许读取」+「允许合约」，IP 白名单填本机公网 IP。凭证只写入本机 .env。":
        "Binance web → avatar → Account → API Management → Create API Key. Enable Read + Futures permissions, set IP whitelist to your public IP. Credentials are written only to the local .env.",
    "连接失败：": "Connection failed: ",
    "连接失败: ": "Connection failed: ",
    "账户查询失败": "Account query failed",
    "权限 enableFutures=": "Permission enableFutures=",
    "交易所拒绝了这把 Key（-2015）。检查是否已启用合约权限、IP 白名单是否包含当前出口 IP。":
        "The exchange rejected this Key (-2015). Check Futures permission is enabled and your public IP is in the whitelist.",
    "测试网拒绝了这把 Key（-2015）。它是在币安主站创建的，测试网要单独建 Key；或把执行模式切回 dry-run / live。网络是通的，开 TUN 不影响这个结果。":
        "Testnet rejected this Key (-2015). It was created on the main site; testnet needs its own Key, or switch execution mode back to dry-run / live. Network is fine; TUN does not affect this.",
    "测试网 Key 与实盘不通用，实盘 Key 会报 -2015。":
        "Testnet and live Keys are not interchangeable; a live Key returns -2015.",
    "凭证已原子写入 .env": "Credentials written atomically to .env",
    "接口未返回昵称": "API did not return a nickname",
    "带单员昵称获取失败：": "Failed to fetch trader nickname: ",
    "未确认时补拉昵称，节流 30 秒一次。": "Retry nickname pull when unconfirmed, throttled to once per 30s.",
    "启动或换人后主动拉一次 detail，立刻显示名字，不等 30 秒轮询。":
        "Pull detail once at startup or after switching traders to show the name immediately, without waiting for the 30s poll.",
    "换人即作废：标题必须先回到「未连接」，等新带单员的接口返回再显示，否则旧名字会挂在新人头上。":
        "Invalidated on trader switch: the title must reset to Not Connected until the new trader's API responds, otherwise the old name sticks to the new one.",
    "只显示**本次会话确认过**的带单员。":
        "Only show traders confirmed in this session.",
    "配置里的 `lead_nickname` 是上次运行留下的缓存，可能是别人的、也可能早被改名；拿它填标题等于把旧数据当事实。确认的唯一来源是一次成功的接口返回。":
        "lead_nickname in config is a cache from the last run; it may belong to someone else or be outdated. The only valid source is a successful API response.",
    "未确认时写「未连接」；确认后写成「昵称 · portfolioId 尾 6 位」。":
        "Show Not Connected until confirmed; after confirmation show Nickname · last 6 digits of portfolioId.",
    "跟单目标 portfolioId=": "Follow target portfolioId=",
    "币安带单本链接里的纯数字 portfolioId。": "The numeric portfolioId from the Binance copy-trade link.",
    "portfolioId 应是带单本链接里的纯数字 ID": "portfolioId should be the numeric ID from the copy-trade link",
    "coin": "coin",

    # ---- 设置页说明（help / caption）----
    "开机自启": "Auto-start on login",
    "开机自启：登录后自动打开并开始轮询。": "Auto-start: launch and begin polling after login.",
    "启动后自动开始轮询": "Start polling on launch",
    "轮询期间阻止系统睡眠（允许息屏）": "Prevent sleep while polling (screen may turn off)",
    "每轮对账补差（漏单自愈）": "Reconcile every cycle (self-heal missed orders)",
    "运行方式": "Runtime",
    "轮询前置门禁：带单员 ID 已填、API Key 已绑定才允许开始。":
        "Pre-flight gate: polling requires a trader ID and a bound API Key.",
    "首次打开程序时 AE 的 portfolioId 还是示例值、也没有 Key，直接轮询只会一轮轮取数失败 / 空跑。":
        "On first launch the portfolioId is a placeholder and no Key exists; polling would just fail or idle each cycle.",
    "这里给出明确原因，让界面把用户带到「运行配置」页先把两件事做好。":
        "A clear reason is shown and the UI guides the user to Settings to set both first.",
    "用 cfg 里的值判断而不是输入框：main() 在控件建好后调用，配置已经 load 完毕。":
        "Judge by values in cfg, not input boxes: main() runs after widgets are built and config is loaded.",
    "同一时间只允许一个实例。": "Only one instance is allowed at a time.",
    "开机自启 + 手动双击是很容易叠在一起的两条路：两个实例各自轮询、各自下单，等于仓位翻倍，而且彼此不知道对方挂过什么。":
        "Auto-start and manual double-click can stack: two instances poll and place orders independently, doubling positions without knowing about each other.",
    "用文件锁，进程退出自动释放，不会留死锁。": "A file lock is released automatically on exit; no stale locks.",
    "已有一个实例在运行（gui.lock 被占用），本次退出。两个实例会各自下一遍单，仓位会翻倍。":
        "Another instance is already running (gui.lock held); exiting. Two instances would each place orders, doubling positions.",

    # ---- 跟单盈亏 / 概览 ----
    "暂无曲线 · 开始轮询后按轮记录净值": "No curve yet · net value is recorded each cycle after polling starts",
    "还没有快照。开始轮询后按「成交 / 权益变化 / 15 分钟锚点」记录；dry-run 与实盘分开存，切模式不会串数据。":
        "No snapshots yet. After polling starts, records are written on trades / equity changes / 15-minute anchors; dry-run and live are stored separately and never mix.",
    "只筛显示区间，不删数据。区间内快照不足时会在下方注明「程序只记录了 X 天」，不会拿更早的点冒充。":
        "Filters the display range only, never deletes data. If the range has too few snapshots, a note shows how many days were recorded; older points are never substituted.",
    " · 该区间内没有成交或权益变化，曲线不足两点": " · no trades or equity changes in this range; fewer than two curve points",
    "再积累一条快照就出曲线": "one more snapshot will draw the curve",
    "暂无成交事件 · 点击「单次运行」取数": "No trade events · click Run Once to fetch",
    "当前无未成交挂单": "No open orders",
    "当前没有持仓": "No open positions",
    "暂无成交": "No trades yet",
    "总敞口 = 仓位名义 ÷ 余额，用来对比你和带单员的杠杆水平。":
        "Total exposure = position notional ÷ balance, for comparing your leverage with the trader's.",
    "按成交历史重放得出（该交易员未公开实时持仓接口）。":
        "Derived from trade history (this trader does not expose a live positions API).",
    "交易员当前仓位：由成交历史重放得出（他公开接口不显示仓位）。":
        "Current trader positions: derived from trade history (their public API does not show positions).",
    "平仓只影响本程序这一笔，不会影响带单员": "Closing affects only your own position, not the trader's",
    "已重算 · 净值与回撤从零重新记录": "Recalculated · net value and drawdown restarted from zero",
    "已清空 · 从零重新记录": "Cleared · recording from zero",

    # ---- 播报 ----
    "操作播报": "Activity Feed",
    "带单员操作播报": "Trader Activity Feed",
    "本程序动作：": "My action: ",
    "本程序动作：挂限价单 ": "My action: placed limit order ",
    "本程序动作：按操作处理": "My action: processed per signal",
    "本程序动作：仅撤单（无仓位可平）": "My action: cancel only (no position to close)",
    "本程序动作：历史未平仓位挂更优价限价单": "My action: placed better-price limit order for historical open position",
    "带单员：": "Trader: ",
    "带单员平仓": "trader closed",
    "带单员平仓即撤单": "cancel order when trader closes",
    "变动金额：": "Change amount: ",
    "成交均价：": "Avg fill price: ",
    "成交数量：": "Fill qty: ",
    "成交金额：": "Fill amount: ",
    "保证金余额：": "Margin balance: ",
    "未实现盈亏：": "Unrealized P&L: ",
    "已实现盈亏：": "Realized P&L: ",
    "口径：": "Basis: ",
    "空仓精确": "exact (flat)",
    "持仓推算（含浮亏估算）": "estimated (with unrealized)",
    "影响：后续开仓的敞口比例按新余额计算": "Impact: future position sizing uses the new balance",

    # ---- 状态栏 / 日志常见整句 ----
    "未运行 · dry-run 本地模拟": "Idle · dry-run (local sim)",
    "取数 / 执行中": "Fetching / executing",
    "跟随中 · ": "Following · ",
    "已停止跟单，仅监控不下单": "Following stopped · monitoring only, no orders",
    "轮询已启动，间隔 ": "Polling started, interval ",
    "轮询已停止": "Polling stopped",
    "执行模式切换：本地模拟（不下单）": "Execution mode: local simulation (no real orders)",
    "执行模式切换：": "Execution mode switched: ",
    "已切换到": "Switched to",
    "跟单目标已切换 ": "Follow target switched ",
    "运行配置已保存": "Settings saved",
    "取数交给后台线程": "Fetch dispatched to background thread",
    "账户权益已同步：": "Account equity synced: ",
    "已清除余额缓存": "Balance cache cleared",
    "已建立基线：": "Baseline established: ",
    "已按当前快照重建基线，从现在开始重新跟单": "Baseline rebuilt from current snapshot; copying from now on",
    "基线已建立 · 目标 ": "Baseline established · target ",
    "换人后清空去重水位并重新建立基线，不会补开新目标的历史单；我账户里已有的挂单继续由引擎管理。":
        "On trader switch, dedup state and baseline are reset; no historical orders of the new target are opened; existing orders in my account stay managed by the engine.",
    "跟单目标 %s -> %s：重置起点，历史仓位不跟": "Follow target %s -> %s: reset origin, historical positions not followed",
    "轮询期间保持系统唤醒": "Keep system awake during polling",
    "当前系统正忙": "System is busy",
    "取数失败": "fetch failed",
    "取数失败: ": "fetch failed: ",
    "带单本接口限流": "copy-trade API rate limited",
    "接口忙时程序会自动退避重连": "the client auto-backs-off and reconnects when the API is busy",
    "带单本接口；detail 60s 缓存，Session 长期复用。": "Copy-trade API; detail cached 60s, session reused.",
    "爆仓保护 · 止损线": "Liquidation Guard · Stop Line",
    "只有在更优价挂单": "Only place orders at better prices",
    "仅当价格优于带单员成交价时挂单。": "Only place orders when the price is better than the trader's fill price.",
    "本地模拟，不下单。": "Local simulation, no real orders.",
    "填写 API Key 后可切换测试网 / 实盘。": "After entering an API Key you can switch to testnet / live.",
    "本地模拟，不下单。 填写 API Key 后可切换测试网 / 实盘。":
        "Local simulation, no real orders. After entering an API Key you can switch to testnet / live.",
    "只影响保证金占用，不改变仓位大小 —— 仓位永远按「他的数量 × 权益比」算。品种最大杠杆低于设定值时会被拒单（-4028），调小即可。":
        "Affects only margin usage, not position size — size is always his qty × equity ratio. If a symbol's max leverage is lower than set, the order is rejected (-4028); lower it.",
    "每 N 秒拉一次全量成交历史。币安对 trade-history 有 11012005 限流，太快反而拿不到数据；接口忙时程序会自动退避重连，事件靠全量历史补回。":
        "Pulls full trade history every N seconds. Binance rate-limits trade-history (error 11012005); too fast means no data. The client auto-backs-off on busy API and recovers events from full history.",
    "日志保留 条数，改动在下次启动生效。": "Log retention (rows); changes take effect on next launch.",
    "日志保留 rows数，改动在下次 生效。": "Log retention (rows); changes take effect on next launch.",
    "最小 5 秒 · 保存后立即生效": "Min 5 s · effective immediately after save",
    "收到后需要下一次轮询才显示": "takes effect on the next poll",
    # 截图复查：这些此前漏掉，导致界面仍有中文
    "只在更优价挂单": "Only place orders at better prices",
    "更优幅度 %": "Improve %",
    "关键字": "Keyword",
    "级别": "Level",
    "0 = 关闭": "0 = off",
    "当前：": "Current: ",
    "未开始轮询：": "Polling not started: ",
    "状态已恢复": "State restored",
    "首次运行": "first run",
    "累计亏损（回撤）达到份额的这个比例，就一键平掉本程序所有仓位，不影响带单员。":
        "When cumulative loss (drawdown) reaches this share percentage, close all my positions with one click; the trader is unaffected.",
    "累计亏损（回撤）达到本程序份额的这个百分比，就一键平掉本程序全部仓位；0 = 关闭。":
        "When cumulative loss (drawdown) reaches this percentage of my share, close all my positions; 0 = off.",
    "就一键平掉本程序全部仓位；0 = 关闭。": "close all my positions; 0 = off.",
}

# 词级兜底：长句里逐词替换，处理日志/播报等动态文案。
# 独立词表：这些词多出现在动态拼接的日志里，不适合做整句精确匹配。
EXTRA_WORDS: dict[str, str] = {
    "就绪": "Ready", "已恢复上次运行状态": "resumed previous state",
    "首轮建立基线": "baseline on first cycle", "历史仓位不跟": "historical positions not followed",
    "间隔": "interval", "秒": "s", "张": " contracts", "笔": " orders",
    "次": " times", "条": " rows", "笔": " orders", "更优": "Improve",
    "容差": "Tolerance",
    "失败": "failed", "成功": "success", "异常": "error", "超时": "timeout",
    "重试": "retry", "跳过": "skipped", "已暂停": "paused", "已恢复": "resumed",
    "已连接": "connected", "已断开": "disconnected", "已保存": "saved",
    "已清除": "cleared", "已撤销": "cancelled", "已成交": "filled",
    "挂单": "order", "订单": "order", "仓位": "position", "持仓": "position",
    "成交": "trade", "信号": "signal", "事件": "event", "动作": "action",
    "余额": "balance", "权益": "equity", "本金": "principal", "额度": "budget",
    "收益": "profit", "亏损": "loss", "回撤": "drawdown", "爆仓": "liquidation",
    "标记价": "mark price", "限价": "limit price", "现价": "market price",
    # 单字词（多/空/开/平/个）不进词表：会误伤「很多」「开始」等正常词。
    # 它们只作为整句 TEXT 的一部分被精确匹配。
    "原因": "reason", "金额": "amount", "时间": "time", "品种": "symbol",
    "方向": "side", "价格": "price", "数量": "qty", "杠杆": "leverage",
    "逐仓": "isolated", "全仓": "cross", "保证金": "margin", "预算": "budget",
    "不足": "insufficient", "未确认": "unconfirmed", "未返回": "not returned",
    "获取": "fetch", "更新": "update", "读取": "read", "写入": "write",
    "账户": "account", "连接": "connection", "网络": "network", "代理": "proxy",
    "直连": "direct", "通道": "channel", "切换": "switch", "模式": "mode",
    "模拟": "sim", "实盘": "live", "测试网": "testnet",
    "开始": "start", "停止": "stop", "暂停": "pause", "完成": "done",
    "配置": "config", "参数": "param", "目标": "target", "来源": "source",
    "警告": "warn", "错误": "error", "信息": "info", "提示": "hint",
}

TEXT.update(LABELS)
_SAFE_SINGLE = {"秒", "张", "笔", "次", "条"}  # 不会组成其它词的量词单字
WORDS: list[tuple[str, str]] = sorted(
    [(k, v) for k, v in {**EXTRA_WORDS, **TEXT}.items()
     if len(k) >= 2 or k in _SAFE_SINGLE],
    key=lambda kv: -len(kv[0]),
)

# 动态日志的固定标签（含 = 或 · 的完整短语）。按长度降序，先长后短。
# 这些是完整短语，替换后不会留下半截中文。
LOG_PHRASES: list[tuple[str, str]] = sorted([
    (" 个快照", " snapshots"),
    (" 个在持仓位 · 总名义 ", " open positions · Notional "),
    (" U · 余额 ", " U · Balance "),
    (" U · 总敞口 ", " U · Exposure "),
    ("币安监控中", "Monitoring Binance"),
    ("本程序权益 ", "Capital "), ("模拟权益 ", "Simulated equity "), ("试算金额 ", "Preview "),
    (" 缩放 ", " Scale "), (" 1 个方向", " 1 side"), (" 个方向", " sides"), (" 项需核对", " to review"),
    (" 项待核对", " to review"), ("上次运行 ", "Last run "), ("新事件 ", "Events "),
    (" · 开 ", " · Open "), (" · 平 ", " · Close "), (" · 仅撤单 ", " · Cancel only "),
    (" · 挂单 ", " · Pending "), ("更优 ", "Offset "), ("容差 ", "Tolerance "),
    ("同步于 ", "Synced "), ("数据过期 · ", "Stale · "), (" 秒前", "s ago"), (" 分钟前", "m ago"),
    ("总额度须为 ", "Budget must be "), ("，总止损不能超过总额度", ". Total stop loss cannot exceed the budget."),
    ("跟单倍数须为 ", "Multiplier must be "), ("每单须为 ", "Per order amount must be "),
    (" 且不超过总额度", " and within budget."),
    ("单笔止盈不能超过 ", "Take profit cannot exceed "), ("单笔止损不能超过 ", "Stop loss cannot exceed "),
    ("币安跟单中", "Copying on Binance"),
    ("更新于 ", "Updated "),
    ("公开查询", "Public data"),
    ("跟进结果", "Follow result"),
    ("仅撤单=", "cancel-only="),
    ("跳过=", "skipped="),
    ("开=", "open="), ("平=", "close="),
    ("开仓跟随：挂单", "Follow open: placed order"),
    ("平仓跟随 ", "Follow close "),
    ("对账补差 ", "Reconcile gap "),
    ("：目标 ", " · target "),
    ("，已跟 ", ", followed "),
    ("，补 ", ", adding "),
    ("张，平掉多少：", " contracts, closing: "),
    ("张 @ ", " contracts @ "),
    (" 张", " contracts"),
    (" · 更优 ", " · Improve "),
    (" · 目标 ", " · target "),
    ("（撤挂单=", " (cancel orders="),
    ("本程序无仓位，仅撤单", "no position in my account, cancel only"),
    ("带单员名义 ", "trader notional "),
    (" 空 ", " Short "), (" 多 ", " Long "),
    ("开仓跟随", "follow open"), ("平仓跟随", "follow close"),
    ("状态已恢复：", "State restored: "),
    ("首次运行", "first run"),
    (" 条 · 当前显示 ", " rows · showing "),
    (" 条 · 上限 ", " rows · limit "),
    (" 条成交事件", " trade events"),
    ("共 ", "Total "),
], key=lambda kv: -len(kv[0]))


def set_language(lang: str) -> None:
    global _lang
    _lang = "en" if str(lang).lower() in ("en", "english") else "zh"


def get_language() -> str:
    return _lang


_WORD_RE = None


def _word_regex():
    global _WORD_RE
    if _WORD_RE is None:
        import re
        alt = "|".join(re.escape(k) for k, _ in WORDS)
        _WORD_RE = re.compile(alt) if alt else None
    return _WORD_RE


_HAN = re.compile("[一-龥]")
_LOOKUP = dict(WORDS)
# Require a distinctive literal before attempting a full message match.
# Adjacent fields are kept separate at the call site.
_PATTERNS = []
for _source, _target in TEMPLATES.items():
    _parts = _source.strip().split("#")
    _anchor = max(_parts, key=len)
    _PATTERNS.append((_anchor, _parts, _target.strip().split("#")))
_PATTERNS.sort(key=lambda entry: -len(entry[0]))


def _fields(text, parts):
    """Match ordered delimiters without backtracking on long diagnostic messages."""
    if not text.startswith(parts[0]) or not text.endswith(parts[-1]):
        return None
    start, end = len(parts[0]), len(text) - len(parts[-1])
    values = []
    for token in parts[1:-1]:
        pos = text.find(token, start, end)
        if pos < 0:
            return None
        values.append(text[start:pos])
        start = pos + len(token)
    if start > end:
        return None
    return values + [text[start:end]]


def translate(text: str) -> str:
    if _lang != "en" or not text or not _HAN.search(text):
        return text
    return _english(text)


def _english(text, depth=0):
    if depth > 6 or not _HAN.search(text):
        return text
    if text in TEXT:
        return TEXT[text]
    stripped = text.strip()
    if stripped and stripped != text:
        return text.replace(stripped, _english(stripped, depth + 1), 1)
    if text.startswith("●   "):
        return "●   " + _english(text[4:], depth + 1)
    if text.startswith("带单员："):
        return "Trader: " + ("Unverified" if text[4:] == "未确认" else text[4:])
    if text.endswith("（模拟）"):
        return _english(text[:-4], depth + 1) + " (simulation)"
    if len(text) < 1800:
        for anchor, tokens, parts in _PATTERNS:
            if anchor in text and (values := _fields(text, tokens)):
                return parts[0] + "".join(_english(v, depth + 1) + tail
                                          for v, tail in zip(values, parts[1:]))
    for sep in ("\n", " ｜ ", "  ·  ", " · ", "。"):
        if sep in text.strip(sep):
            return (". " if sep == "。" else sep).join(
                _english(part, depth + 1) for part in text.split(sep))
    return _phrases(text)


def _phrases(text):
    """把中文文本译为英文；非中文或已英文则原样返回。"""
    if _lang != "en" or not text:
        return text
    if text in TEXT:
        return TEXT[text]
    rx = _word_regex()
    if rx is None:
        return text
    # 动态日志：先按完整短语替换（安全，不会切碎词）。
    out = text
    for zh, en in LOG_PHRASES:
        if zh in out:
            out = out.replace(zh, en)
    # 词级替换只在「整句被完全译完」时才接受；否则保留原文，避免
    # 「抓频率 / liquidatio保护」这类半中半英乱码。
    if any("\u4e00" <= c <= "\u9fff" for c in out):
        rx = _word_regex()
        if rx is not None:
            lookup = _LOOKUP
            cand = rx.sub(lambda m: lookup.get(m.group(0), m.group(0)), out)
            if not any("\u4e00" <= c <= "\u9fff" for c in cand):
                out = cand
        if any("\u4e00" <= c <= "\u9fff" for c in out):
            return text
    for a, b in (("，", ", "), ("：", ": "), ("；", "; "),
                 ("（", " ("), ("）", ")"), ("。", "."), ("、", ", ")):
        out = out.replace(a, b)
    return out


_SRC = "_i18n_src"   # Qt property：翻译前的原文


def _restore_or_translate(widget, key: str, getter, setter) -> None:
    # QTableWidgetItem 不是 QWidget，没有 property()；用 Qt.UserRole 存原文。
    # Refresh the source when the app updates a price, status or action.
    # Keep Qt.UserRole available for the table's business data.
    item = hasattr(widget, "data") and hasattr(widget, "setData")
    current = getter()
    role = Qt.UserRole + (101 if key == "text" else 103)
    cache = widget.data(role) if item else widget.property(_SRC + "_" + key)
    if not cache and (not current or not _HAN.search(current)):
        return
    if isinstance(cache, list) and len(cache) == 2 and cache[1] == current:
        src = cache[0]
    else:
        src = current
    shown = translate(src)
    if shown != src and isinstance(widget, QPushButton) and key == "text":
        shown = shown.replace("&", "&&")
    if current != shown:
        setter(shown)
    if cache != [src, shown]:
        if item:
            widget.setData(role, [src, shown])
        else:
            widget.setProperty(_SRC + "_" + key, [src, shown])


def set_text(widget, source):
    """Render a dynamic caption immediately and retain its source for switching back."""
    shown = translate(source)
    if isinstance(widget, QPushButton) and shown != source:
        shown = shown.replace("&", "&&")
    widget.setProperty(_SRC + "_text", [source, shown])
    if widget.text() != shown:
        widget.setText(shown)


def apply_widget(root: QWidget) -> None:
    """递归遍历控件树，应用当前语言的文本。"""
    if root is None or not _lang:
        return
    for w in [root] + list(root.findChildren(QWidget)):
        if w.property("keepNativeLanguage"):
            continue
        for key, getter, setter in (
                ("hint", w.toolTip, w.setToolTip),
                ("name", w.accessibleName, w.setAccessibleName),
                ("description", w.accessibleDescription, w.setAccessibleDescription)):
            if getter() or w.property(_SRC + "_" + key):
                _restore_or_translate(w, key, getter, setter)
        if isinstance(w, QTabWidget):
            for i in range(w.count()):
                src = w.property(_SRC + "_tab")
                if not isinstance(src, list):
                    src = [w.tabText(i) for i in range(w.count())]
                    w.setProperty(_SRC + "_tab", src)
                if i < len(src):
                    w.setTabText(i, translate(src[i]) if _lang == "en" else src[i])
        if isinstance(w, QComboBox):
            src = w.property(_SRC + "_items")
            if not isinstance(src, list) or len(src) != w.count():
                src = [w.itemText(i) for i in range(w.count())]
                w.setProperty(_SRC + "_items", src)
            for i in range(min(len(src), w.count())):
                if w.property("nativeItems") and i:
                    continue
                value = translate(src[i])
                if w.itemText(i) != value:
                    w.setItemText(i, value)
        if isinstance(w, QTableWidget):
            if w.property(_SRC + "_lang") != _lang:
                w.setProperty(_SRC + "_lang", _lang)
                w.viewport().update()
            for c in range(w.columnCount()):
                item = w.horizontalHeaderItem(c)
                if item is not None:
                    _restore_or_translate(item, "hint", item.toolTip, item.setToolTip)
                    _restore_or_translate(
                        item, "text", lambda it=item: it.text(),
                        lambda v, it=item: it.setText(v))
            for r in range(w.rowCount()):
                for c in range(w.columnCount()):
                    item = w.item(r, c)
                    if item is not None and not item.data(Qt.UserRole + 102):
                        if item.toolTip():
                            _restore_or_translate(item, "hint", item.toolTip, item.setToolTip)
                        _restore_or_translate(
                            item, "text", lambda it=item: it.text(),
                            lambda v, it=item: it.setText(v))
        if isinstance(w, QLabel):
            _restore_or_translate(
                w, "text", w.text, w.setText)
        elif isinstance(w, (QPushButton, QCheckBox)):
            _restore_or_translate(
                w, "text", w.text, w.setText)
        elif isinstance(w, (QLineEdit, QTextEdit)):
            _restore_or_translate(
                w, "placeholder", w.placeholderText, w.setPlaceholderText)
        # QTextEdit（播报/日志）是富文本，逐条重画由业务层负责，这里跳过以免
        # 破坏字符格式。


_last_apply = 0.0


def apply_when_dirty(root: QWidget, min_interval: float = 0.25) -> None:
    """事件泵里调用：英文状态下节流重贴动态表格的译文。"""
    if _lang != "en":
        return
    global _last_apply
    now = time.monotonic()
    if now - _last_apply < min_interval:
        return
    _last_apply = now
    apply_widget(root)
