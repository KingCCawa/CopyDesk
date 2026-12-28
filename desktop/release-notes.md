## 消息通知与跟单复盘

- **操作提醒**　打开「运行配置 → 偏好设置 → 配置消息通知」。QQ 和个人微信通过 PushPlus 转发，钉钉与企业微信用群机器人，邮箱走加密 SMTP。默认全部关闭，支持单独测试。
- **币安**　区分带单员信号与账户委托结果。实盘和测试网运行时可继续后台模拟跟单。新增模拟组合对比、回撤分析、匿名海报和实盘净值分享图。
- **OKX**　查看带单员跟单盈亏曲线，按订单合并分笔成交并导出筛选结果。账户成交提醒需留在该页并开启自动刷新。

[中文指南](https://github.com/KingCCawa/CopyDesk/blob/v1.1.0/docs/GUIDE.zh-CN.md#notifications) · [升级与迁移](https://github.com/KingCCawa/CopyDesk/blob/v1.1.0/docs/GUIDE.zh-CN.md#upgrade) · [官网演示](https://kingccawa.github.io/CopyDesk/)

升级前核对持仓、挂单和止损，备份本机配置和数据。安装版与源码版使用不同目录。通知可能延迟或丢失，成交请以交易所记录为准。

## Notifications and execution review

- **Alerts**　Open Settings → General → Configure notifications. Connect QQ or WeChat via PushPlus, DingTalk or WeCom via group robots, or email via encrypted SMTP. All channels are off by default.
- **Binance**　Separate lead signals from account order outcomes. Keep paper portfolios running alongside live or testnet sessions, compare traders, review drawdown and export anonymous charts.
- **OKX**　Review copy P&L by trader, group fills by order and export filtered rows. Stay on Account Fills with auto-refresh enabled to receive fill alerts.

[User guide](https://github.com/KingCCawa/CopyDesk/blob/v1.1.0/docs/GUIDE.md#notifications) · [Upgrade notes](https://github.com/KingCCawa/CopyDesk/blob/v1.1.0/docs/GUIDE.md#upgrade)

Check positions, open orders and stops before upgrading. Back up local data. Installers and source checkouts use separate profiles. Confirm trades at the exchange since notifications can be delayed or missed.

**Downloads**　Windows x64 EXE (unsigned) · macOS arm64 or Intel DMG (ad hoc signed, unnotarized) · Linux amd64 DEB or tar.gz. The Windows source update ZIP is for existing source users. Verify downloads with SHA256SUMS.txt.
