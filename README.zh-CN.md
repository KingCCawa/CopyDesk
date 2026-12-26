<p align="center"><a href="README.md">English</a>　/　<strong>简体中文</strong></p>

<p align="center">
  <a href="desktop/icon.svg"><img src="https://cdn.jsdelivr.net/gh/KingCCawa/CopyDesk@v0.5.4/desktop/icon.svg" width="88" height="88" alt="CopyDesk"></a>
</p>

<h1 align="center">CopyDesk</h1>

<p align="center"><strong>在一个桌面窗口里，跟踪币安合约和 OKX 永续。</strong><br>
  Windows　·　macOS　·　Linux
</p>

<p align="center">
  <a href="#install"><strong>下载安装 v0.5.4</strong></a>　·
  <a href="#start">首次使用</a>　·
  <a href="#okx-gallery">OKX 界面</a>　·
  <a href="#dev">开发与测试</a>　·
  <a href="https://github.com/KingCCawa/CopyDesk/issues">反馈问题</a>
</p>

<p align="center">
  <a href="docs/copydesk.png"><img src="https://cdn.jsdelivr.net/gh/KingCCawa/CopyDesk@v0.5.4/docs/copydesk.png" width="100%" alt="CopyDesk · 模拟账户净值与持仓"></a>
  <br><sub>币安模拟盘 · 示例数据　·　<a href="https://github.com/KingCCawa/CopyDesk/releases/download/v0.5.4/CopyDesk-Screenshots.zip">下载全部截图</a></sub>
</p>

查看带单员开平仓、核对自己的成交和仓位。无需密钥就能试用币安模拟盘、浏览 OKX 公开带单。按 **F1** 可离线查看对应的操作示例。

> [!IMPORTANT]
> **币安由本机执行，OKX 官方跟单由交易所执行。** 关闭软件会中断本机监控，已经提交的委托仍可能成交。关闭窗口、停止刷新或清空凭证都不会终止 OKX 官方跟单。

<a name="install"></a>

## 安装与启动

从 [GitHub Release](https://github.com/KingCCawa/CopyDesk/releases/tag/v0.5.4) 下载对应平台的安装包。已包含 Python 和 Qt，安装后直接打开 CopyDesk，**无需运行批处理文件**。

| 平台 | 下载 | 安装与启动 |
| --- | --- | --- |
| Windows x64 | [安装程序 EXE](https://github.com/KingCCawa/CopyDesk/releases/download/v0.5.4/CopyDesk-Windows-x64-Setup.exe) | 双击安装程序，从开始菜单或桌面打开 CopyDesk |
| Mac · Apple 芯片 | [ARM64 DMG](https://github.com/KingCCawa/CopyDesk/releases/download/v0.5.4/CopyDesk-macOS-arm64.dmg) | 打开磁盘映像，将 CopyDesk 拖到「应用程序」 |
| Mac · Intel | [Intel DMG](https://github.com/KingCCawa/CopyDesk/releases/download/v0.5.4/CopyDesk-macOS-x86_64.dmg) | 同上。在「关于本机」查看芯片类型 |
| Linux x86_64 | [DEB](https://github.com/KingCCawa/CopyDesk/releases/download/v0.5.4/CopyDesk-Linux-amd64.deb) · [tar.gz](https://github.com/KingCCawa/CopyDesk/releases/download/v0.5.4/CopyDesk-Linux-x86_64.tar.gz) | Debian / Ubuntu 用软件安装器打开 DEB。其他兼容桌面系统解压 tar.gz，运行文件夹中的 CopyDesk |

用 [SHA256SUMS.txt](https://github.com/KingCCawa/CopyDesk/releases/download/v0.5.4/SHA256SUMS.txt) 核对下载文件。Windows 版未做发布者签名，Mac 版只有本地签名，未经过 Apple 公证。系统可能拦截首次启动。实盘尚未通过真实账户端到端验证，建议先用模拟盘或公开查询。

**原来双击 start-gui.bat 启动？** 安装版和源码版的配置目录相互独立。请先核对挂单与止损，关闭程序，将 [Windows 源码更新包](https://github.com/KingCCawa/CopyDesk/releases/download/v0.5.4/CopyDesk-Windows-Source-Update.zip) 解压到另一个文件夹，把原有 CopyDesk 文件夹拖到 `update-copydesk.bat` 上。需要 Python 3.12。干净的 Git 主分支会从 GitHub 快进更新，普通源码目录会先在同级目录备份被替换的文件。配置、密钥、日志和数据库保留在原处。更新后仍用 `start-gui.bat` 启动，鼠标悬停左上角图标可查看版本和路径。

<details>
<summary><b>从旧版升级、迁移数据与卸载</b></summary>

先核对挂单、止损和持仓，关闭旧版开机自启，等可以安全中断监控时退出所有实例。源码版使用项目目录，安装版使用下表中的个人目录。

| 平台 | 安装版数据目录 |
| --- | --- |
| Windows | `%LOCALAPPDATA%\CopyDesk` |
| macOS | `~/Library/Application Support/CopyDesk` |
| Linux | `$XDG_DATA_HOME/copydesk`，默认 `~/.local/share/copydesk` |

1. 离线备份原目录的 `.env`、`gui-config.json`、`state*.db*` 和需要的日志。数据库与同名的 WAL、SHM 文件要一起保留。
2. 安装版不会自动扫描旧目录。要迁移时，首次启动前把备份复制到空的数据目录。目标已经有记录时先分别备份，避免覆盖或混用不同账户的账本。
3. 重新核对账户、带单员、模式、自动监控和仓位。源码版与安装版使用不同的锁，同一账户请只运行一份。卸载前关闭开机自启。卸载程序后个人数据仍保留。

</details>

<a name="start"></a>

## 第一次使用

点击标题栏右侧的 **EN / 中文** 即时切换软件语言，也可以按 **Ctrl+7** 进入 **偏好设置 → 界面语言**。切换后自动记住选择。部分日志和交易所返回的消息仍保留原文。

无需 API Key 就能试用两条路径。币安选择 **模拟盘**，OKX 选择 **获取榜单**。点左上角的平台名称即可切换，黄色按钮标出当前平台。截图使用离线示例数据。

## 币安

### 选带单员并跑一次模拟

1. 点标题栏 **选择带单员**，或按 **Ctrl+7** 后进入「交易接入」。
2. 点 **从榜单选择**，留空浏览公开榜单，或输入昵称搜索。双击目标行，或选中后点「填入 ID」。也可以直接粘贴币安合约带单员主页链接或数字 ID。链接一般包含 `/copy-trading/lead-details/`。
3. 核对数字 ID 后点 **应用带单员**。填入候选值和保存其他设置都不会切换带单员。更换已使用的带单员前请先核实挂单、仓位和账本，切换时程序会尝试撤销入场挂单并重建跟单记录。
4. 右侧「执行模式」选 **模拟盘**，点 **开始监控**。等首次同步成功，在「跟单盈亏 → 仓位对账」查看目标、账本、实际和差额。只监控时不会启动自动跟单。
5. 需要调整模拟本金时，先在「仓位对账」试算。试算不会改写历史，停止监控后才能点「应用模拟本金」。重新开始监控并等数据同步。
6. 在「运行配置 → 风控限制」核对限额，然后点 **检查并跟单**。确认窗口显示模拟盘、正确的带单员和金额后再点「确认启动」。在「操作播报」「成交事件」「未成交挂单」和「事件日志」查看结果。

公开流水可能延迟或缺失。启动监控时会建立历史基线。自动开仓只考虑有效期内仍未平的批次，默认有效期 240 秒，可设置 30 至 900 秒。仓位对账使用的历史范围更大，看到差额不意味着下一轮一定下单。

| [币安 · 交易接入](docs/binance-setup.png) | [币安 · 倍数跟单](docs/binance-multiplier.png) |
| :---: | :---: |
| <a href="docs/binance-setup.png"><img src="https://cdn.jsdelivr.net/gh/KingCCawa/CopyDesk@v0.5.4/docs/binance-setup.png" width="100%" alt="币安 · 交易接入"></a> | <a href="docs/binance-multiplier.png"><img src="https://cdn.jsdelivr.net/gh/KingCCawa/CopyDesk@v0.5.4/docs/binance-multiplier.png" width="100%" alt="币安 · 倍数跟单"></a> |

### 币安倍数跟单

按 **Ctrl+B** 展开右侧「币安跟单参数」，分别设置 **跟单倍数（0.1–10×，每档 0.1×，默认 1×）** 和 **下单杠杆**。保存配置，等待同步完成，再点「检查并跟单」。跟单期间倍数锁定，需要先停止跟单才能修改。修改不会直接撤单或调整旧仓，调高倍数后恢复跟单可能触发补差。

例如，带单员用 1,000 USDT 本金持有 10,000 USDT 仓位，你的管理资金是 100 USDT。同价时，0.1× 对应 100 USDT，0.5× 对应 500 USDT，1× 对应 1,000 USDT。把下单杠杆设为 100× 不会再次放大目标。调低倍数不会自动撤销挂单或缩减已有仓位。

目标数量 = 带单员有效仓位数量 × 我方资金基数 ÷ 带单员钱包余额 × 跟单倍数。最后按合约步进向下取整。预览按可见仓位的开仓价值估算，可能包含已经超过跟单有效期的仓位。

[查看 100 USDT 示例](docs/binance-multiplier.png) · 带单员名义仓位为钱包的 90%，选 5× 跟单后目标是 450 USDT。若下单杠杆为 2×，预计需要 225 USDT 保证金。资金基数为 100 USDT 时，理论上最多约能跟到 2.22×。实际还会受已有持仓、挂单、交易所限额、手续费和行情影响。

保证金不足时，程序保持设定的杠杆，按可用额度缩量。低于交易所最低要求时跳过，可在事件日志查看原因。减仓按带单员的平仓比例处理，倍数只参与计算开仓和补差目标。**仓位放大会放大亏损。**

**100× 杠杆会改变盈亏吗？** 同样持有 1,000 USDT 的线性合约，反向波动 1% 的毛亏损约为 10 USDT。20× 初始保证金约 50 USDT，100× 约 10 USDT。逐仓可能在跌满或涨满 1% 前就触发强平，全仓还要看账户抵押品和其他仓位。提高杠杆也可能使原先受保证金限制的实际仓位增大。预览按各仓分别反向波动 1% 估算限额生效前的损失，未计手续费和资金费，不能用于推算强平价。程序从 50× 起提示高杠杆风险，实际可用杠杆以账户、合约和风控上限为准。

### 测试网与实盘

1. 停止币安监控。在「运行配置 → 交易接入」选验证环境，填写该环境的 API Key 和 Secret，点 **保存并连接**。验证成功后程序会将凭证写入本机 `.env`。连接成功不会启动跟单。
2. 在右侧选择与验证环境一致的执行模式，保存配置。模拟盘在本机撮合，测试网使用测试账户，**实盘会提交真实委托**。更换账户前先处理旧账户的未决委托和持仓。
3. 开始监控，等待账户与带单员数据同步。核对管理额度、杠杆、每个品种和总敞口上限、止损线，再决定是否确认跟单。**管理额度填 0 表示按全部可用管理基准计算**，需要限额时应填写正数并核对确认页。
4. 「停止监控」会一起停止币安本地跟单。**停止跟单不会自动撤单或平仓**，已发出的请求仍可能成交。「一键全平」也会处理只有手动仓的品种。同方向有跟单仓和手动仓时，只平已确认的托管份额。请在操作后核对剩余数量。

### 升级前先检查币安旧仓

新版在币安测试网和实盘通过账户成交明细核对托管量。例如两次查询都持有 0.05 张，但原仓已平、随后又手动买回 0.05 张，只要两笔成交完整返回，旧跟单任务就不能再平掉这笔新仓。

**升级前请先核对旧仓和未结订单，并备份状态库。** 旧仓缺少入场单号、账户成交查询失败或数据不一致时，程序会暂停相关托管操作，可能包括紧急平仓。请直接到币安检查仓位和止损，连接恢复后可在「风控中心 → 重新核对成交」重试。原止损覆盖量超出已核实的托管量时，后台会尝试撤销该止损，余仓需要重新设置保护。详见[成交归属与恢复](https://github.com/KingCCawa/CopyDesk/blob/v0.5.4/docs/TERMINAL.md#成交归属与恢复)。

### 币安交易所止损与平仓余量

1. 先按[测试网验收教程](https://github.com/KingCCawa/CopyDesk/blob/v0.5.4/docs/TESTNET.md)检查连接。只读检查不会下单。交易所止损需要手动设置，本地模拟盘和 OKX 不使用此入口。
2. 在「跟单盈亏 → 概览 → 当前持仓」选中一行，点 **交易所止损…**。多仓输入低于当前标记价的触发价，空仓输入高于标记价的触发价。核对方向和已成交的托管数量后确认。
3. 在「未成交挂单 → 管理交易所止损」查询或撤销。**待核实期间不能假定已有保护**，请到交易所核对客户单号。已挂单的止损在程序退出后仍可能触发，市价成交可能有滑点或剩余量。
4. 设置止损后，该品种暂停加仓。程序主动减仓前会先撤销止损。**减仓后或撤销成功但平仓失败时，需要为余仓重新设置止损。** 止损意外失效时，程序会持续提示，重启后仍暂停该合约加仓。可在「当前持仓」重新设置，或在「管理交易所止损」核实后明确解除限制。
5. 在「风控中心 → 处理平仓余量…」核对剩余张数、选择补平或保留。已确认部分成交并撤销或过期的跟单全平和风控全平，满足条件时最多自动补平一次。回执不明时只查原单。若核对到仓位不足或持仓查询失败，余量转为人工处理。紧急风控可以接管已确认结束的普通减仓。详见[风控与故障处理](https://github.com/KingCCawa/CopyDesk/blob/v0.5.4/docs/TERMINAL.md#风控与故障处理)。

## OKX

### 浏览带单员

1. 点左上角 **OKX** 或按 **Ctrl+8**。当前窗口直接切换，左侧分为「公开查询」和「我的账户」。
2. 点 **获取榜单**，从下拉框选择带单员即可查询。也可以粘贴 OKX 带单主页链接或区分大小写的 16 位、18 位 `uniqueCode`，再点「查询仓位」。支持包含 `/copy-trading/account/` 或 `/copy-trading/lead-trader/` 的主页链接。
3. 查看 30 天胜率、当前仓位和最近最多 100 条平仓记录。未公开字段显示为「—」。张数与币数单位不同，程序仅对有合约规格的标准 USDT 线性永续换算币数和名义金额。
4. 点 **每 15 秒刷新** 开启定时查询。切回币安后刷新仍可继续。更改带单员、进入「我的账户」下的页面或点「停止刷新」会关闭公开查询的定时刷新。

<a name="okx-gallery"></a>

### OKX 界面预览

点击图片查看大图。截图使用示例数据。在 OKX 的任一页面按 **F1** 可离线查看对应截图。

| [当前带单](docs/okx-positions.png) | [历史平仓](docs/okx-history.png) |
| :---: | :---: |
| [![当前带单](https://cdn.jsdelivr.net/gh/KingCCawa/CopyDesk@v0.5.4/docs/okx-positions.png)](docs/okx-positions.png) | [![历史平仓](https://cdn.jsdelivr.net/gh/KingCCawa/CopyDesk@v0.5.4/docs/okx-history.png)](docs/okx-history.png) |

| [操作播报](docs/okx-activity.png) | [账户成交](docs/okx-fills.png) |
| :---: | :---: |
| [![操作播报](https://cdn.jsdelivr.net/gh/KingCCawa/CopyDesk@v0.5.4/docs/okx-activity.png)](docs/okx-activity.png) | [![账户成交](https://cdn.jsdelivr.net/gh/KingCCawa/CopyDesk@v0.5.4/docs/okx-fills.png)](docs/okx-fills.png) |

| [跟单盈亏](docs/okx-pnl.png) | [官方跟单设置](docs/okx-settings.png) |
| :---: | :---: |
| [![跟单盈亏](https://cdn.jsdelivr.net/gh/KingCCawa/CopyDesk@v0.5.4/docs/okx-pnl.png)](docs/okx-pnl.png) | [![官方跟单设置](https://cdn.jsdelivr.net/gh/KingCCawa/CopyDesk@v0.5.4/docs/okx-settings.png)](docs/okx-settings.png) |

### 看带单员操作和自己的盈亏

| 页面 | 数据范围 |
| --- | --- |
| 操作播报 | 按本地时间列出带单员公开的开平仓、方向、杠杆和均价。公开记录可能延迟。仓位从列表消失时，程序不会据此推断已平仓。 |
| [跟单盈亏](docs/okx-pnl.png) | 仅包含正在跟随的带单员。按昵称或代码筛选后，同币种显示小计。累计、今日和浮动盈亏分别取自 OKX，不重复相加。 |
| 账户成交 | 最近 3 天最多 100 笔永续成交，含手动交易。支持按合约筛选。用 OKX 的 `fillTime` 显示本地成交时间，精确到毫秒。已实现盈亏和手续费分别列出，不猜测归属哪位带单员。 |

查看个人数据时，点「账户验证」，选择环境并填写对应的可读取账户数据的 OKX 凭证。返回「跟单盈亏」或「账户成交」点 **刷新账户数据** 或按 **F5**，无需填写带单员代码或启动跟单。可开启每 15 秒刷新，离开该页即停止。首次同步不响铃，后续新成交可触发提示音。清空凭证或切换环境会清除报表。

### 核对和管理官方跟单

1. 确认选中的是目标带单员，进入「OKX 官方跟单」。默认选择 OKX 模拟环境。填写对应环境的 Key、Secret 和 Passphrase，点 **核对跟单状态**。模拟环境不支持时会显示错误，程序不会自动改用实盘。
2. 首次启动时按下表填写，点击 **检查并启动跟单**。已有跟单时，点 **载入现有设置**，修改后点 **检查并修改跟单**，逐项比较修改前后的参数。若原来未设置总止损，请在提交前手动补填。参数不全或需要移除已有单笔保护时，请在 OKX 操作。
3. 复核环境、带单员和参数，输入完整带单员代码确认。核对从点击按钮起计时 60 秒，包含网络等待。提交前程序会再次检查账户状态和平台限额。如果交易所的原设置已经变化，程序会中止修改。
4. 手动停止时，重新核对，点 **停止跟单并保留仓位** 并确认。已有仓位须自行管理和平仓。超时或结果不明时，先回 OKX 核实，程序不会自动重试。

[查看 OKX 跟单设置截图](docs/okx-settings.png) · 离线查看请按 **F1 → OKX 跟单**。

| 选项 | 填写方法 |
| --- | --- |
| 跟单方式 | 固定金额按 USDT 填写。倍数预设 0.1–10×，每档 0.1×，也可手填小数，`0.5` 表示带单员订单价值的一半。提交的倍数须同时符合 0.1–10× 和 OKX 允许的范围。杠杆和成交由 OKX 管理。 |
| 保证金模式 | 默认逐仓。也可选择全仓或跟随带单员，后两种可能使用全仓保证金。 |
| 合约范围 | 自选 USDT 永续时用英文逗号分隔，例如 `BTC-USDT-SWAP,ETH-USDT-SWAP`。选择同步时，合约随带单员增减，手填列表不再生效。 |
| 总额度与总止损 | CopyDesk 要求两项均填写正数，单位为 USDT。**实盘使用真实资金，总额度不保证最大亏损。** |
| 单笔止盈与止损 | 可选，按百分数填写，`10` 代表 10%。核对账户后可查看 OKX 返回的上限。 |
| 触发总止损后 | 可跟随带单员平仓、手动管理仓位或立即市价平仓。市价平仓可能产生滑点。 |

**关闭 CopyDesk、清空凭证、停止刷新或停止币安跟单，都不会终止已开启的 OKX 官方跟单。** 币安的本地风控和盈亏账本不覆盖 OKX。OKX 凭证仅保存在当前程序内，切换平台会保留，切换 OKX 环境、点「清空凭证」或退出程序会清空。

本版本使用 OKX 全球站接口。地区、跟单名额、账户权限和模拟环境支持情况以平台返回为准。私有接口尚未使用真实账户完成端到端验证。参考 [OKX API v5 跟单文档](https://www.okx.com/docs-v5/en/#order-book-trading-copy-trading)。

## 提示音和快捷键

币安在 **操作播报** 页设置，OKX 在页面右上角设置。两边共用「声音提示」开关和音色，修改后自动保存。点击「试听」可预听经典双音、玻璃风铃、水滴、木琴、短脉冲、暮色。OKX 定时刷新以首次结果为基线，后续出现新的开仓或平仓记录才提醒。声音由程序本地生成。

| 快捷键 | 操作 |
| --- | --- |
| Ctrl+1 至 Ctrl+7 | 切回币安并打开对应的左侧页面，Ctrl+2 打开操作播报，Ctrl+7 打开运行配置 |
| Ctrl+8 | 切到 OKX，保留上次查看的页面 |
| Ctrl+B | 在币安页面展开或收起参数栏 |
| F1 | 打开离线指南，查看版本、打开数据目录或访问最新发布页。复制版本信息只包含程序版本、系统、处理器架构、Qt 版本和安装类型 |
| F5 | 刷新当前平台。币安跟单期间受同步限制 |

## 常见问题

- **榜单搜不到人**　检查是否为公开合约带单员。币安可用完整昵称搜索，或直接复制带单员主页链接。请勿粘贴个人账户 UID、短链接或其他平台的链接。
- **查询超时或失败**　在币安「运行配置 → 网络代理」检查并保存网络设置。连接测试只覆盖部分公开地址，不能证明账户权限或 OKX 请求正常。请同时检查本机时钟、网络和服务可用性。
- **委托待核实**　币安平仓请求没有收到确认时，先在「风控中心」复制客户订单号，到交易所核对成交量。程序会按原订单号查询。请保留状态库，避免重复手动下单。
- **平仓待处理**　入场撤单或持仓未核实，程序会保留这笔减仓。恢复跟单前请核对品种、方向和比例。重新启用后，即使公开记录已经滚出窗口，也可能执行待处理的平仓。
- **开机自启设置失败**　查看窗口底部和事件日志里的错误。保存失败会恢复原来的勾选状态，同名但属于其他安装目录的快捷方式会保留。
- **按钮不可用**　币安请检查是否已应用带单员、同步成功且验证环境一致。OKX 请先核对跟单状态，修改凭证、环境或带单员后需重新核对。
- **看不到左侧文字**　窄窗口会自动收起导航文字。悬停图标查看名称，或把窗口拉宽。
- **没有声音**　先点「试听」，检查系统音量和输出设备。Linux 需要 pw-play、paplay 或 aplay 其中之一。连续事件不会叠加播放。

<a name="dev"></a>

## 从源码运行与测试

使用 64 位 Python 3.12。在项目根目录创建并激活虚拟环境后执行以下命令。Windows 源码用户也可以继续使用 [start-gui.bat](start-gui.bat)。

```sh
python -m pip install -r requirements.txt
python -B offline_check.py
python gui.py
```

要自己制作安装包，请使用[v0.5.4源码](https://github.com/KingCCawa/CopyDesk/tree/v0.5.4)。在目标系统安装 `desktop/requirements.txt` 后执行 `python desktop/build.py`。Windows 需要 Inno Setup 6，macOS 需要系统签名和磁盘映像工具，Linux 需要 dpkg。产物和 SHA-256 校验表位于 `dist/installers/`。

### 数据、测试和许可

关闭程序后再备份 `.env`、`gui-config.json`、`state*.db*` 和需要保留的 `logs/`。这些文件包含个人配置、凭证或交易记录，请勿分享或提交到仓库。更新程序时保留原文件。示例截图使用离线数据。

运行 `python -B offline_check.py` 可在临时目录检查引擎、账本、接口模拟和 Qt 界面。该检查隔离本机账户配置并禁用外部网络。`run_all.py` 包含联网及账户探测，不能作为离线检查的替代。

要复查缺失流水和断线恢复，运行 `python -B offline_check.py --stress`。它会在基础自检之外，用临时模拟账户分别重放多头和空头记录，共 10,000 轮，包含 48 次状态恢复。

更多细节见 [运行与维护说明](docs/TERMINAL.md)、[维护文档](MAINTENANCE.md) 和 [变更记录](CHANGELOG.md)。项目采用 [MIT 许可](LICENSE)，依赖与修改见 [第三方说明](THIRD-PARTY.md)。
