## CopyDesk v1.2.0 · OKX 模拟跟单与交易员分析

- **OKX 模拟跟单**　从操作播报开始跟踪新仓，暂停期间的新仓会跳过。模拟净值按可用报价分段显示，仓位消失后等待平仓记录确认。历史回放可比较不同单笔金额，筛选并导出逐笔差异。
- **交易员与账户**　查看交易员画像、盈亏来源和连亏情况。账户持仓、未成交挂单和风控中心支持筛选与导出。账户视图包含手动交易，风控提示不会自动平仓。
- **币安跟单**　按开仓批次保存带单员钱包估值，减少余额变化引起的错误补单。公开数据无法确认带单员是否转账。
- **日常操作**　用 Ctrl+F 搜索表格，按渠道选择机器人和邮件提醒。升级会沿用旧版的提醒范围。
- **GitHub Star 专属**　只读验证后可使用星海主题、F11 专注看盘及自定义分享卡。普通黑白主题和经典卡片仍可直接使用。若未提供设备授权入口，请安装 [GitHub CLI](https://cli.github.com/) 并在本机运行 `gh auth login --hostname github.com`，再返回工作台验证。

[OKX 使用指南](https://github.com/KingCCawa/CopyDesk/blob/v1.2.0/docs/GUIDE.zh-CN.md#okx-review) · [升级与迁移](https://github.com/KingCCawa/CopyDesk/blob/v1.2.0/docs/GUIDE.zh-CN.md#upgrade) · [官网演示](https://kingccawa.github.io/CopyDesk/?lang=zh)

升级前请核对持仓、挂单和止损，备份本机配置和数据。安装版和源码版使用不同目录。OKX 持续模拟记录仅保留在本次会话中，退出前请导出。模拟结果不代表实盘成交。

## OKX paper copy and trader analysis

- **Paper copy on OKX** tracks new positions, skips entries during pauses and waits for confirmed exits. Compare entry sizes in historical replay and export filtered results. Gaps in pricing split the equity chart into separate segments.
- **Trader and account views** show P&L sources, losing streaks, holdings, open orders and risk indicators. Account data includes manual trades. Risk alerts never close positions automatically.
- **Binance** keeps a wallet estimate for each entry batch to avoid adding to an old position solely because the lead balance fell. Public data cannot confirm transfers.
- **Workspace** adds Ctrl+F table search and channel-specific bot and email alerts. Existing notification filters carry over.
- **GitHub Star extras** include Star Sea, F11 focus mode and customizable share cards after a read-only check. Standard light and dark themes and classic cards remain available to everyone. If device authorization is unavailable, install [GitHub CLI](https://cli.github.com/), run `gh auth login --hostname github.com` locally and return to CopyDesk to verify.

[OKX guide](https://github.com/KingCCawa/CopyDesk/blob/v1.2.0/docs/GUIDE.md#okx-review) · [Upgrade notes](https://github.com/KingCCawa/CopyDesk/blob/v1.2.0/docs/GUIDE.md#upgrade)

Check positions, open orders and stops and back up local data before upgrading. Installed and source builds use separate profiles. Export OKX paper sessions before quitting. Simulated results do not predict live fills.

**Downloads**　Windows x64 EXE (unsigned) · macOS arm64 or Intel DMG (ad hoc signed, unnotarized) · Linux amd64 DEB or tar.gz. The Windows source update ZIP is for existing source users. Verify downloads with SHA256SUMS.txt.
