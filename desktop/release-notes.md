## CopyDesk 1.0 · 首个正式版

第一次使用，建议先在「跟单盈亏 → 模拟跟单」里比较交易员。无需交易所密钥，程序不会提交真实订单。

- **零滑点模拟跟单** 按公开成交均价回放，支持搜索、排序、已实现余额曲线、七日归因和完整流水 CSV。前三位无需登录，已点 Star 的用户可主动验证 GitHub 身份后添加更多交易员。验证仅本次有效。未配置设备授权时可使用 GitHub CLI。
- **币安与 OKX 工作台** 支持币安公开监控、独立设置跟单倍数与下单杠杆、跟单质量复盘，以及查看 OKX 官方跟单与账户成交。
- **中英文界面** 首次启动可选语言。按 Ctrl+K 快速导航，按 F1 查看离线指南。
- **旧版升级** 先备份个人数据并核对持仓、挂单和止损。旧模拟盘配置进入公开监控。原来从源码启动的用户可使用 [Windows 源码更新包](https://github.com/KingCCawa/CopyDesk/releases/download/v1.0.0/CopyDesk-Windows-Source-Update.zip)，安装版和源码版使用不同的数据目录。

Windows x64 下载 Setup.exe，Mac 按芯片选择 arm64 或 x86_64 的 DMG，Linux x86_64 选择 DEB 或 tar.gz。请用 SHA256SUMS.txt 核对文件。Windows 安装包未签名，Mac 版未经过 Apple 公证。

公开记录可能延迟或不完整。模拟结果不含手续费、资金费和强平，无法代表实盘表现。本版未进行实盘端到端验证。关闭工作台不会停止 OKX 官方跟单。

[中文使用指南](https://github.com/KingCCawa/CopyDesk/blob/v1.0.0/README.zh-CN.md)

## First stable release

Open **Copy P&L → Paper copy** to compare traders using public fills. No exchange credentials or real orders are involved.

- **Paper copy** replays published average prices with zero simulated slippage. Search and sort traders, inspect realized balances, review seven-day P&L and export fills. The first three traders need no login. Users who have starred the project can verify their GitHub account to add more for this session. GitHub CLI works without a configured device login.
- **Binance and OKX** include public monitoring on Binance, separate controls for copy size and order leverage, execution reviews and OKX native copy activity.
- **Languages and navigation** select English or Chinese at first launch. Use Ctrl+K for quick navigation and F1 for offline guides.
- **Upgrading** back up your profile and check open orders, positions and stops. Old simulation profiles open in Public monitor. Installed builds use a separate data folder from source checkouts.

Choose Setup.exe for Windows x64, the arm64 or x86_64 DMG for your Mac, or DEB or tar.gz for Linux x86_64. Check downloads against SHA256SUMS.txt. Windows packages are unsigned. Mac builds are ad hoc signed without notarization.

Public fills can be delayed or incomplete. Paper results exclude fees, funding and liquidation. Live trading has not been tested end to end. Closing CopyDesk does not stop OKX native copying.

[English guide](https://github.com/KingCCawa/CopyDesk/blob/v1.0.0/README.md)
