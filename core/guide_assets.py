"""Shared manifest for the guide, offline tests, installers and screenshot archive."""

# Same index order as the OKX workspace, independent of the guide's display order.
OKX_STEMS = ("okx-positions", "okx-history", "okx-settings", "okx-pnl", "okx-activity", "okx-fills",
             "okx-holdings", "okx-pending")

PAGES = (
    ("binance-setup", "币安接入", "Binance",
     "选择带单员 → 从榜单选择 → 应用带单员。点「开始监控」查看公开信号。用虚拟本金请打开「跟单盈亏 → 模拟跟单」。",
     "Select Trader → Browse Traders → Apply Trader. Click Monitor for public signals. For virtual funds, open Copy P&L → Paper copy."),
    ("trials", "模拟跟单", "Paper copy",
     "跟单盈亏 → 模拟跟单。填写虚拟本金，选择交易员和起始时间，点「开始模拟跟单」。按公开成交均价回放，不含手续费、资金费和强平。可按昵称或 ID 搜索，点表头排序。选中交易员查看收益曲线或导出 CSV。暂停后可管理名单。",
     "Copy P&L → Paper copy. Choose starting funds, traders and a time range. Fills use public average prices, excluding fees, funding and liquidation. Search by name or ID and click a column to sort. Select a trader for Balance or CSV export. Pause to manage the list."),
    ("binance-multiplier", "币安倍数", "Binance sizing",
     "币安跟单倍数放大等比仓位。图中资金 100 USDT，5 倍跟单在 2 倍杠杆下预计需要 225 USDT。实际下单会缩量或跳过。",
     "Binance scales the proportional target. Here, 5× copying at 2× leverage needs an estimated 225 USDT against 100 USDT of capital. Entries are reduced or skipped."),
    ("entry-gaps", "漏单分析", "Entry gaps",
     "模拟数据。成交事件 → 漏单分析，点分类按原因筛选，双击查看时间线。待补量是当时目标减账本已覆盖量，待核实的委托不计入零成交。",
     "Sample data. Open Trade Events → Entry gaps, filter by category, then double-click for the timeline. Qty needed excludes units already on the ledger. Unverified orders are excluded from unfilled."),
    ("okx-positions", "当前带单", "OKX positions",
     "点击「获取榜单」选择带单员，或粘贴主页链接后查询仓位。公开查询无需密钥。退出 CopyDesk 不会停止 OKX 官方跟单。",
     "Click Load Traders or paste a trader link, then select Get Positions. Public data needs no key. Quitting CopyDesk does not stop copying on OKX."),
    ("okx-activity", "操作播报", "Activity",
     "点「平仓分析」查看公开样本胜率，或用「模拟跟单回放」调整本金和每笔金额。回放仅使用公开平仓，未计费用和未平仓。",
     "Use Close analysis for sample win rates or Paper replay to vary capital and entry size. Replay excludes fees and positions still open."),
    ("okx-history", "历史平仓", "Closed",
     "这里显示带单员最近最多 100 笔公开平仓。核对方向、开平仓价和时间。个人收益请查看「跟单盈亏」。",
     "Check prices, direction and exit times for up to 100 public closes by this trader. See Copy P&L for your own results."),
    ("okx-pnl", "跟单盈亏", "Copy P&L",
     "示例数据。填写凭证后刷新账户数据。打开曲线并选择带单员，至少两次有效刷新后可分享盈亏。图片包含环境、金额和时间。",
     "Sample data. Enter credentials and refresh Copy P&L. Open the chart and select a trader. Share P&L after two samples. Images show environment, amounts and times."),
    ("okx-holdings", "账户持仓", "My positions",
     "刷新账户数据，双击查看已加载的成交。「风控中心」随持仓刷新检查强平距离与合约占比，按 F5 更新。仅供查看，不会自动止损。",
     "Refresh and double-click for loaded fills. Risk Center follows position updates. Press F5 to check liquidation gaps and concentration. No automatic stops."),
    ("okx-pending", "未成交挂单", "Open orders",
     "按挂单时长筛选，勾选「最久优先」查看成交进度。双击按订单号查看已加载的成交。按 F5 更新，未匹配不代表未成交。",
     "Filter by age and select Oldest first to review fill progress. Double-click for loaded fills by ID. Press F5 to update. A missing match does not rule out a fill."),
    ("okx-fills", "账户成交", "Fills",
     "按合约筛选最近 3 天最多 100 笔永续成交。时间精确到毫秒，手续费单列。包含手动交易，无法按带单员归属。",
     "Filter up to 100 perpetual fills from the last 3 days. Local times show milliseconds. Fees are separate. Manual trades are included and trader attribution is unavailable."),
    ("okx-settings", "OKX 跟单", "OKX settings",
     "核对状态后可载入现有设置。倍数 0.5 表示订单价值的一半，单笔止盈止损按百分数填写。总额度不保证最大亏损。",
     "Check status to load current settings. A multiplier of 0.5 means half the order value. Enter targets and stops as percentages. The budget does not cap losses."),
    ("copydesk", "净值概览", "Overview",
     "模拟数据。净值曲线包含浮动盈亏。切换图表周期只影响显示，交易参数和持仓保持不变。",
     "Sample data. The equity curve includes unrealized P&L. Switching time ranges only changes the view."),
    ("star-workspace", "星海工作室", "Star Sea Studio",
     "点标题栏海浪图标，验证 GitHub Star 后可启用星海主题。按 F11 切换专注看盘。分享时可切换样式、隐藏具体时刻。点击恢复默认或退出应用即可还原。",
     "Open the wave icon in the title bar and verify your GitHub Star. Use F11 for focus mode. Choose a card style and hide the time of day before sharing. Restore defaults or quit to reset."),
)

IMAGES = tuple(stem + suffix for stem, *_ in PAGES for suffix in (".png", "-en.png"))


def guide_index(okx_index=None, *, review=False, paper=False):
    stem = OKX_STEMS[okx_index] if okx_index is not None else "binance-setup"
    if okx_index is None and paper:
        stem = "trials"
    elif okx_index is None and review:
        stem = "entry-gaps"
    return next(i for i, page in enumerate(PAGES) if page[0] == stem)


if __name__ == "__main__":
    for filename in IMAGES:
        print("docs/" + filename)
