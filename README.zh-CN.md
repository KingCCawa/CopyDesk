<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="desktop/icon.svg">
  <img src="desktop/icon-light.svg" width="96" height="96" alt="CopyDesk">
</picture>

# CopyDesk

### 模拟跟单，核对成交，接收交易提醒。

**币安合约和 OKX 永续合约的桌面跟单工作台。**<br>用虚拟本金比较交易员，逐笔复盘成交。查看公开数据和模拟跟单无需 API Key。

**[接入社交平台机器人](docs/GUIDE.zh-CN.md#notifications)** · QQ 机器人（PushPlus）· 钉钉群机器人 · 企业微信群机器人<br>也可通过 PushPlus 发到个人微信，或接入自己的 SMTP 邮箱。

[![CopyDesk v1.1.0](https://img.shields.io/badge/release-v1.1.0-DFC08C?labelColor=24272B)](https://github.com/KingCCawa/CopyDesk/releases/tag/v1.1.0) [![Windows x64](https://img.shields.io/badge/Windows-x64-176DC1?labelColor=24272B)](#install) [![macOS Apple silicon & Intel](https://img.shields.io/badge/macOS-Apple%20silicon%20%2B%20Intel-51555C?logo=apple&logoColor=white&labelColor=24272B)](#install) [![Linux x86_64](https://img.shields.io/badge/Linux-x86__64-51555C?logo=linux&logoColor=white&labelColor=24272B)](#install) [![MIT](https://img.shields.io/badge/license-MIT-398471?labelColor=24272B)](LICENSE)

**[官网与在线演示](https://kingccawa.github.io/CopyDesk/)**　·　[下载](#install)　·　[消息通知](#notifications)　·　[快速上手](#start)　·　[中文指南](docs/GUIDE.zh-CN.md)　·　[反馈问题](https://github.com/KingCCawa/CopyDesk/issues)　·　[English](README.md)

<a href="docs/live-poster.png"><img src="docs/live-poster.png" width="840" alt="币安实盘跟单分享图，使用示例数据展示净值变化和最大回撤"></a>

<sub>实盘跟单分享图 · 示例数据 · v1.1.0　·　<a href="docs/GUIDE.zh-CN.md#live-share">如何导出</a>　·　<a href="https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-Screenshots.zip">下载截图包</a></sub>

</div>

## 实盘跟单分享图怎么看？

上图用虚构数值展示[实盘跟单分享图](docs/GUIDE.zh-CN.md#live-share)的版式。实际导出使用本次币安实盘跟单的净值变化，包含浮动盈亏，也会受出入金影响。图中隐藏金额、交易员和合约。

## 模拟跟单的浮动盈亏和已实现盈亏怎么看？

在[模拟跟单工作台](docs/trials.png)中，每位交易员的模拟本金都是 **1,000 USDT**。North Pier 的 49 USDT 收益已经全部实现。River 07 亏了 24.50 USDT，其中 9 USDT 来自已平仓交易，另外 15.50 USDT 仍是浮亏。

选中交易员，打开 **收益曲线**，逐笔查看平仓如何改变余额。切到 **模拟持仓**，查看哪些仓位还在影响总盈亏。

<a name="install"></a>

## 下载 CopyDesk

| Windows | macOS | Linux |
| :---: | :---: | :---: |
| [x64 安装程序](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-Windows-x64-Setup.exe) | [Apple 芯片](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-macOS-arm64.dmg) · [Intel 芯片](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-macOS-x86_64.dmg) | [DEB](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-Linux-amd64.deb) · [tar.gz](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-Linux-x86_64.tar.gz) |

安装包已包含 Python 和 Qt。Windows 版未签名，Mac 版未经 Apple 公证，系统可能拦截首次启动。

[版本说明](https://github.com/KingCCawa/CopyDesk/releases/tag/v1.1.0) · [SHA-256 校验](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/SHA256SUMS.txt) · [Windows 源码更新包](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-Windows-Source-Update.zip) · [升级与迁移](docs/GUIDE.zh-CN.md#upgrade)

<a name="start"></a>
<a name="币安"></a>

## 第一次模拟跟单

1. 首次打开选择语言，进入 **币安 → 跟单盈亏 → 模拟跟单**。
2. 填写每人本金，从榜单选择交易员，或粘贴币安带单主页链接。前三位无需登录。
3. 选 **含近期订单** 回放当前能看到的成交，或选 **从现在开始** 只记录新订单。点 **开始模拟跟单**。

选中有模拟成交的交易员，打开 [分析与分享](docs/GUIDE.zh-CN.md#insights)。查看九项体检指标，在共同时间段比较三位交易员，或保存一张[匿名海报](docs/paper-poster.png)。

**边实盘边模拟**　切到实盘或测试网后，主面板显示 **跟单状态**。已启动的模拟跟单继续在后台运行。进入 **运行配置 → 偏好设置 → 后台模拟跟单**，可暂停、继续或打开独立窗口。[查看并行运行说明](docs/GUIDE.zh-CN.md#background)

模拟跟单只读取公开数据，不会下单。开平仓按公开成交均价计算，模拟滑点为零。公开记录可能延迟或缺失，结果也未计手续费、资金费和强平。

<details>
<summary><b>想同时比较更多交易员？</b></summary>

点「添加更多」，每行填一个 ID 或链接。第 4 位起，已给项目点 Star 的用户可通过 GitHub 验证解除人数上限。CopyDesk 只查询 Star 状态，不会代点或保存令牌。验证在退出后失效，历史记录仍可查看。

每批最多同步 3 位，批次间隔约一分钟。名单越长，每位交易员更新越慢。搜索和排序只影响表格显示。暂停后可在「管理名单」调整实际同步顺序。

[验证与名单管理](docs/GUIDE.zh-CN.md#paper) · [查看设备授权示例](docs/paper-star.png)

</details>

## 星夜工作室

**源码版**点标题栏的星光图标，只读验证 GitHub Star 后，本次启动即可使用星夜主题、**F11** 专注看盘和两款新分享卡。分享时还能隐藏具体时刻。未验证也可以使用深色、浅色和经典分享卡。

[![星夜主题下的 OKX 跟单盈亏，示例数据](docs/star-workspace.png)](https://kingccawa.github.io/CopyDesk/#star-studio)

[在线切换分享卡样式](https://kingccawa.github.io/CopyDesk/#star-studio) · [离线使用与恢复默认](docs/GUIDE.zh-CN.md#star-studio)

<a name="sizing"></a>
<a name="币安倍数跟单"></a>

## 跟单倍数和下单杠杆有什么区别？

**带单员只转出资金，会跟着加仓吗？** 币安源码版按开仓批次保存首次观察到的钱包估值。余额变化本身不会放大旧批次的补差目标。公开数据无法确认余额变化的原因。[查看计算边界](docs/GUIDE.zh-CN.md#entry-basis)

**跟单倍数决定目标仓位，下单杠杆影响所需保证金。** 假设按资金比例换算出的目标仓位是 1,000 USDT，1× 跟单时，把下单杠杆从 10× 调到 20×，预计初始保证金从 100 降到 50 USDT，目标仓位仍是 1,000 USDT。

| 跟单倍数 · 调整目标仓位 | 下单杠杆 · 查看预计保证金 |
| :---: | :---: |
| [![跟单倍数调至 2×，目标仓位为 2,000 USDT](docs/adjust-copy.png)](docs/adjust-copy.png) | [![按 1× 跟单，使用 20× 下单杠杆](docs/adjust-leverage.png)](docs/adjust-leverage.png) |

交易对有杠杆上限，实际委托还受账户档位、可用保证金和风控限制。[查看降档、缩量和跳过委托的例子](docs/GUIDE.zh-CN.md#sizing)

<a name="源码版新增的复盘功能"></a>

## 为什么这一单没跟上？

在 **成交事件 → 漏单分析** 里选中信号，按 `Enter` 查看时间线。比如计划买入 1 个单位，可用保证金只够下单 0.6，撤单前成交了 0.35。这笔信号会同时出现在「缩量」和「部分成交」中。

| [按原因筛选](docs/entry-gaps.png) | [逐笔核对时间线](docs/entry-timeline.png) |
| :---: | :---: |
| [![按合约和原因筛选入场信号](docs/entry-gaps.png)](docs/entry-gaps.png) | [![从本机首次观察到订单终态核实](docs/entry-timeline.png)](docs/entry-timeline.png) |

<a name="okx-gallery"></a>

## OKX

源码版 **操作播报 → 交易员画像** 按币种查看最大盈利占比、剔除最大盈利后的盈亏、连亏和持仓时长。可选加载 BTC 行情，或查看连续刷新时观察到的净加仓。[了解样本范围](docs/GUIDE.zh-CN.md#okx-profile)

源码版 **模拟跟单回放 → 仓位对比** 可以用同一批记录比较不同单笔金额，查看回撤和峰值占用，并拆分盈亏变化有多少来自仓位大小、多少来自少跟或多跟的交易。[查看计算示例](docs/GUIDE.zh-CN.md#okx-sizes)

源码版**模拟明细筛选**　持续模拟和历史回放都可以双击一行锁定合约，再按平仓盈亏或跳过原因筛选。已平盈亏小计和明细 CSV 只统计匹配记录，净值曲线和净值 CSV 保留整场数据。持续模拟支持暂停和继续。

源码版 **操作播报 → 持续模拟跟单** 无需密钥，跟踪新观察到的公开 USDT 永续仓位，收到明确平仓记录后结算。详见[跟踪范围和 CSV 导出](docs/GUIDE.zh-CN.md#okx-review)。

**操作播报 → 模拟跟单回放** 无需密钥，可调整虚拟本金和每笔金额，按公开平仓均价回放。**账户持仓 → 风控中心** 随持仓刷新检查强平距离和合约集中度。两项均为源码版的本地分析功能，支持 CSV 导出，不会下单。

源码版在 **操作播报 → 平仓分析** 中按合约和方向查看公开平仓表现。进入 **跟单盈亏曲线 → 分享盈亏** 可生成单个带单员的区间盈亏图，保留环境和金额，隐藏昵称与代码。

**当前源码版**新增[账户持仓](docs/okx-holdings.png)和[未成交挂单](docs/okx-pending.png)。按合约和方向对照交易员公开仓位，双击挂单核对已加载的成交。两页均为只读，包含手动交易。

按带单员查看[跟单盈亏曲线](docs/okx-pnl.png)，在[账户成交](docs/okx-fills.png)中合并同一订单的分笔成交。支持导出当前筛选结果，详见[复盘指南](docs/GUIDE.zh-CN.md#okx-review)。

按 `Ctrl+8` 切到 OKX，点 **获取榜单**。无需 API Key 即可看公开仓位和最近平仓。连接账户后，可把带单员操作和自己的成交分开核对。

| [公开仓位](docs/okx-positions.png) | [我的跟单盈亏](docs/okx-pnl.png) |
| :---: | :---: |
| [![OKX 带单员公开仓位](docs/okx-positions.png)](docs/okx-positions.png) | [![OKX 账户按带单员查看盈亏](docs/okx-pnl.png)](docs/okx-pnl.png) |

> [!IMPORTANT]
> **币安跟单在本机运行，OKX 官方跟单由交易所运行。** 关闭 CopyDesk 会中断本地监控，已提交的委托仍可能成交，OKX 官方跟单也会继续。实盘尚未完成端到端验证。接入账户前请先阅读[账户与风控说明](docs/GUIDE.zh-CN.md#accounts)。

<a name="dev"></a>

<a name="notifications"></a>

## 社交平台机器人与邮件提醒

| 接收渠道 | 接入方式 |
| --- | --- |
| QQ 机器人、个人微信 | 在 PushPlus 绑定账号，填写个人令牌 |
| 钉钉群机器人、企业微信群机器人 | 填写机器人 Webhook，钉钉支持加签 |
| 邮箱 | 填写自己的 SMTP 服务器、发件邮箱和授权码 |

所有渠道默认关闭。群内成员均可见机器人消息。机器人只接收提醒，不接受下单指令。

打开 **运行配置 → 偏好设置 → 配置消息通知**，选择带单员操作、账户操作、风控提醒或跟单状态，测试后启用需要的渠道。带单员信号和自己的账户成交分开提示。接收 OKX 成交提醒时，请留在账户成交页并开启自动刷新。

[预览消息示例](https://kingccawa.github.io/CopyDesk/#notifications) · [配置方法与隐私说明](docs/GUIDE.zh-CN.md#notifications)

## 文档与开发

[在线逐笔复盘](https://kingccawa.github.io/CopyDesk/#demo) · [仓位计算器](https://kingccawa.github.io/CopyDesk/#sizing) · [源码架构与事件流](docs/ARCHITECTURE.md)

- [完整使用指南](docs/GUIDE.zh-CN.md) · [币安测试网验收](docs/TESTNET.md) · [运行与恢复](docs/TERMINAL.md)
- [源码运行与离线测试](docs/GUIDE.zh-CN.md#dev) · [更新记录](CHANGELOG.md) · [提交问题](https://github.com/KingCCawa/CopyDesk/issues)
- [MIT 许可](LICENSE) · [第三方说明](THIRD-PARTY.md)

在应用内按 `F1` 打开当前页面的离线指南，按 `Ctrl+K` 搜索功能。反馈问题前请遮住密钥、账户 ID 和订单信息。

## Star History

<a href="https://www.star-history.com/?repos=KingCCawa%2FCopyDesk&amp;type=date&amp;legend=top-left">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/chart?repos=KingCCawa/CopyDesk&amp;type=date&amp;theme=dark&amp;legend=top-left">
    <img alt="CopyDesk 在 GitHub 上的 Star 数量变化" src="https://api.star-history.com/chart?repos=KingCCawa/CopyDesk&amp;type=date&amp;legend=top-left" width="100%">
  </picture>
</a>
