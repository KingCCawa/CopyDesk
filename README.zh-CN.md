<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="desktop/icon.svg">
  <img src="desktop/icon-light.svg" width="76" height="76" alt="CopyDesk">
</picture>

# CopyDesk

**币安合约与 OKX 永续合约的开源桌面跟单工作台**

用虚拟本金比较交易员，按订单核对成交和漏单。查看公开数据和模拟跟单无需 API Key。

[![CopyDesk v1.1.0](https://img.shields.io/badge/release-v1.1.0-DFC08C?labelColor=24272B)](https://github.com/KingCCawa/CopyDesk/releases/tag/v1.1.0) [![Windows x64](https://img.shields.io/badge/Windows-x64-176DC1?labelColor=24272B)](#install) [![macOS Apple silicon & Intel](https://img.shields.io/badge/macOS-Apple%20silicon%20%2B%20Intel-51555C?logo=apple&logoColor=white&labelColor=24272B)](#install) [![Linux x86_64](https://img.shields.io/badge/Linux-x86__64-51555C?logo=linux&logoColor=white&labelColor=24272B)](#install) [![MIT](https://img.shields.io/badge/license-MIT-398471?labelColor=24272B)](LICENSE)

**[在线模拟](https://kingccawa.github.io/CopyDesk/?lang=zh#demo)　·　[下载 v1.1.0](#install)　·　[快速上手](#start)　·　[使用指南](docs/GUIDE.zh-CN.md)　·　[English](README.md)**

[机器人与邮件提醒](#notifications)　·　QQ 和个人微信（PushPlus）　·　钉钉和企业微信群机器人　·　SMTP 邮箱

<a href="https://kingccawa.github.io/CopyDesk/?lang=zh#screens"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/workspace-dark.png"><img src="docs/workspace-light.png" width="960" alt="CopyDesk · OKX 跟单盈亏 · 源码版示例数据"></picture></a>

<sub>OKX 跟单盈亏 · 源码版示例数据 · <a href="docs/workspace-light.png">浅色</a> · <a href="docs/workspace-dark.png">深色</a></sub>

</div>

<a name="install"></a>

## 选择版本

**[正式版 v1.1.0](https://github.com/KingCCawa/CopyDesk/releases/tag/v1.1.0)** 支持币安后台模拟跟单、OKX 成交复盘和机器人提醒。按系统选择下方安装包。

**[从源码运行](docs/GUIDE.zh-CN.md#dev)**，即可体验 OKX 持续模拟、交易员画像、仓位对比、风控中心和星海工作室。这些功能尚未包含在 v1.1.0 安装包中。

| Windows | macOS | Linux |
| :---: | :---: | :---: |
| [x64 安装程序](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-Windows-x64-Setup.exe) | [Apple 芯片](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-macOS-arm64.dmg) · [Intel 芯片](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-macOS-x86_64.dmg) | [DEB](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-Linux-amd64.deb) · [tar.gz](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-Linux-x86_64.tar.gz) |

安装包已包含 Python 和 Qt。Windows 版未签名，Mac 版未经 Apple 公证，系统可能拦截首次启动。

[版本说明](https://github.com/KingCCawa/CopyDesk/releases/tag/v1.1.0) · [SHA-256 校验](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/SHA256SUMS.txt) · [Windows 源码更新包](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-Windows-Source-Update.zip) · [升级与迁移](docs/GUIDE.zh-CN.md#upgrade)

<a name="start"></a>
<a name="币安"></a>

## 币安 · 第一次模拟跟单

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

<details>
<summary><b>模拟跟单的浮动盈亏和已实现盈亏怎么看？</b></summary>

在[模拟跟单工作台](docs/trials.png)中，每位交易员的模拟本金都是 **1,000 USDT**。North Pier 的 49 USDT 收益已经全部实现。River 07 亏了 24.50 USDT，其中 9 USDT 来自已平仓交易，另外 15.50 USDT 仍是浮亏。

选中交易员，打开 **收益曲线**，逐笔查看平仓如何改变余额。切到 **模拟持仓**，查看哪些仓位还在影响总盈亏。

</details>

<a name="sizing"></a>
<a name="币安倍数跟单"></a>

### 跟单倍数和下单杠杆有什么区别？

**带单员只转出资金，会跟着加仓吗？** 币安源码版按开仓批次保存首次观察到的钱包估值。余额变化本身不会放大旧批次的补差目标。公开数据无法确认余额变化的原因。[查看计算边界](docs/GUIDE.zh-CN.md#entry-basis)

**跟单倍数决定目标仓位，下单杠杆影响所需保证金。** 假设按资金比例换算出的目标仓位是 1,000 USDT，1× 跟单时，把下单杠杆从 10× 调到 20×，预计初始保证金从 100 降到 50 USDT，目标仓位仍是 1,000 USDT。

| 跟单倍数 · 调整目标仓位 | 下单杠杆 · 查看预计保证金 |
| :---: | :---: |
| [![跟单倍数调至 2×，目标仓位为 2,000 USDT](docs/adjust-copy.png)](docs/adjust-copy.png) | [![按 1× 跟单，使用 20× 下单杠杆](docs/adjust-leverage.png)](docs/adjust-leverage.png) |

交易对有杠杆上限，实际委托还受账户档位、可用保证金和风控限制。[查看降档、缩量和跳过委托的例子](docs/GUIDE.zh-CN.md#sizing)

<a name="源码版新增的复盘功能"></a>

### 为什么这一单没跟上？

在 **成交事件 → 漏单分析** 里选中信号，按 `Enter` 查看时间线。比如计划买入 1 个单位，可用保证金只够下单 0.6，撤单前成交了 0.35。这笔信号会同时出现在「缩量」和「部分成交」中。

| [按原因筛选](docs/entry-gaps.png) | [逐笔核对时间线](docs/entry-timeline.png) |
| :---: | :---: |
| [![按合约和原因筛选入场信号](docs/entry-gaps.png)](docs/entry-gaps.png) | [![从本机首次观察到订单终态核实](docs/entry-timeline.png)](docs/entry-timeline.png) |

<a name="okx-gallery"></a>

## OKX · 从公开仓位到成交复盘

按 `Ctrl+8` 切到 OKX，点 **获取榜单**。无需 API Key 即可查看[公开仓位](docs/okx-positions.png)和最近平仓。连接账户后，可按交易员查看[跟单盈亏](docs/okx-pnl.png)，把[分笔成交](docs/okx-fills.png)合并到同一订单。

**源码版新增**

| 想查什么 | 在哪里看 |
| --- | --- |
| 去掉最大一笔盈利，剩下的交易还赚钱吗？ | [交易员画像](docs/GUIDE.zh-CN.md#okx-profile)按币种展示盈亏、连亏和持仓时长。 |
| 从今天开始跟，会发生什么？ | [持续模拟](docs/GUIDE.zh-CN.md#okx-review)记录新观察到的公开 USDT 永续仓位，收到明确平仓记录后结算。可暂停、继续并导出 CSV。 |
| 每笔投入翻倍，会错过哪些交易？ | [回放与仓位对比](docs/GUIDE.zh-CN.md#okx-sizes)用同一批公开平仓记录，对比回撤、资金占用和跳过原因。 |
| 为什么我的仓位和交易员不同？ | 在[账户持仓](docs/okx-holdings.png)按合约和方向核对，双击[挂单](docs/okx-pending.png)查看已加载的成交。两个页面都包含手动交易。 |
| 风险集中在哪个合约？ | **账户持仓 → 风控中心** 随持仓刷新检查合约集中度和强平距离。 |

模拟和回放只做本地分析，不会下单。筛选后的明细与小计只包含匹配记录，净值曲线仍展示整场模拟。

> [!IMPORTANT]
> **币安跟单在本机运行，OKX 官方跟单由交易所运行。** 关闭 CopyDesk 会中断本地监控，已提交的委托仍可能成交，OKX 官方跟单也会继续。实盘尚未完成端到端验证。接入账户前请先阅读[账户与风控说明](docs/GUIDE.zh-CN.md#accounts)。

<a name="notifications"></a>

## 社交平台机器人与邮件提醒

| 接收渠道 | 接入方式 |
| --- | --- |
| QQ 机器人、个人微信 | 在 PushPlus 绑定账号，填写个人令牌 |
| 钉钉群机器人、企业微信群机器人 | 填写机器人 Webhook，钉钉支持加签 |
| 邮箱 | 填写自己的 SMTP 服务器、发件邮箱和授权码 |

所有渠道默认关闭。源码版可以为每个渠道单独选择事件。群内成员均可见机器人消息。机器人只接收提醒，不接受下单指令。

打开 **运行配置 → 偏好设置 → 配置消息通知**，选择带单员操作、账户操作、风控提醒或跟单状态，测试后启用需要的渠道。带单员信号和自己的账户成交分开提示。接收 OKX 成交提醒时，请留在账户成交页并开启自动刷新。

[预览消息示例](https://kingccawa.github.io/CopyDesk/?lang=zh#notifications) · [配置方法与隐私说明](docs/GUIDE.zh-CN.md#notifications)

<a name="star-studio"></a>

## 星海工作室与分享卡

源码版点标题栏的海浪图标，通过只读 GitHub Star 验证后，可开启星海主题，按 `F11` 切换专注看盘。深色、浅色和经典分享卡无需验证。退出后恢复普通主题。

| [星海](docs/star-night.png) | [极光](docs/star-aurora.png) |
| :---: | :---: |
| [![星海实盘分享图示例](docs/star-night.png)](docs/star-night.png) | [![极光实盘分享图示例](docs/star-aurora.png)](docs/star-aurora.png) |

图中为虚构数据。[币安实盘分享图](docs/GUIDE.zh-CN.md#live-share)展示本次跟单的净值变化，包含浮动盈亏，也受出入金影响。图片隐藏金额、交易员和合约。OKX 卡片仍显示金额和交易环境。可关闭插画或选择「仅日期」。

[在线切换样式](https://kingccawa.github.io/CopyDesk/?lang=zh#star-studio) · [离线使用与恢复默认](docs/GUIDE.zh-CN.md#star-studio) · [经典分享卡](docs/live-poster.png)

<a name="dev"></a>

## 文档与开发

[在线逐笔复盘](https://kingccawa.github.io/CopyDesk/?lang=zh#demo) · [仓位计算器](https://kingccawa.github.io/CopyDesk/?lang=zh#sizing) · [源码架构与事件流](docs/ARCHITECTURE.md)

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
