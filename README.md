<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="desktop/icon.svg">
  <img src="desktop/icon-light.svg" width="76" height="76" alt="CopyDesk">
</picture>

# CopyDesk

**Open-source desktop copy trading for Binance Futures and OKX perpetuals**

Compare traders with virtual funds, trace missed entries and match fills to orders. Explore public data and try paper copy without API keys.

[![CopyDesk v1.1.0](https://img.shields.io/badge/release-v1.1.0-DFC08C?labelColor=24272B)](https://github.com/KingCCawa/CopyDesk/releases/tag/v1.1.0) [![Windows x64](https://img.shields.io/badge/Windows-x64-176DC1?labelColor=24272B)](#install) [![macOS Apple silicon & Intel](https://img.shields.io/badge/macOS-Apple%20silicon%20%2B%20Intel-51555C?logo=apple&logoColor=white&labelColor=24272B)](#install) [![Linux x86_64](https://img.shields.io/badge/Linux-x86__64-51555C?logo=linux&logoColor=white&labelColor=24272B)](#install) [![MIT](https://img.shields.io/badge/license-MIT-398471?labelColor=24272B)](LICENSE)

**[Try the demo](https://kingccawa.github.io/CopyDesk/?lang=en#demo)　·　[Download v1.1.0](#install)　·　[Quick start](#start)　·　[Guide](docs/GUIDE.md)　·　[简体中文](README.zh-CN.md)**

[Bot and email alerts](#notifications)　·　QQ and WeChat via PushPlus　·　DingTalk and WeCom bots　·　SMTP

<a href="https://kingccawa.github.io/CopyDesk/?lang=en#screens"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/workspace-dark-en.png"><img src="docs/workspace-light-en.png" width="960" alt="CopyDesk · OKX copy P&amp;L · Sample data from the source build"></picture></a>

<sub>OKX copy P&amp;L · Sample data from the source build · <a href="docs/workspace-light-en.png">Light</a> · <a href="docs/workspace-dark-en.png">Dark</a></sub>

</div>

<a name="install"></a>

## Choose a build

**[Stable v1.1.0](https://github.com/KingCCawa/CopyDesk/releases/tag/v1.1.0)** includes background paper copy on Binance, OKX fill review and messaging alerts. Choose an installer below.

**[Run from source](docs/GUIDE.md#dev)** for OKX paper tracking, trader profiles, size comparisons, Risk Center and Star Sea Studio. These features are not in the v1.1.0 installers.

| Windows | macOS | Linux |
| :---: | :---: | :---: |
| [x64 installer](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-Windows-x64-Setup.exe) | [Apple silicon](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-macOS-arm64.dmg) · [Intel](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-macOS-x86_64.dmg) | [DEB](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-Linux-amd64.deb) · [tar.gz](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-Linux-x86_64.tar.gz) |

Python and Qt are bundled. Windows builds are unsigned. Mac builds are ad hoc signed without Apple notarization. Your system may block the first launch.

[Release notes](https://github.com/KingCCawa/CopyDesk/releases/tag/v1.1.0) · [SHA-256 checksums](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/SHA256SUMS.txt) · [Windows source update](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-Windows-Source-Update.zip) · [Upgrade guide](docs/GUIDE.md#upgrade)

<a name="start"></a>

## Binance · Start paper copy

1. Choose **English** on the welcome screen. Open **Binance → Copy P&L → Paper copy**.
2. Set the starting balance per trader. Select **Browse** or paste a Binance trader link. The first three traders need no login.
3. Choose **Recent orders** to replay visible fills or **From now** to follow new orders. Select **Start paper copy**.

Select a trader with paper fills and open [Analyze and share](docs/GUIDE.md#insights). Review nine metrics, compare three traders over the same period or save an [anonymous poster](docs/paper-poster-en.png).

**Run paper copy alongside a live session**. Live and testnet show **Status** in the main panel while paper sync continues. Use **Settings → General → Background paper copy** to pause, resume or open its own window. [How the two sessions work](docs/GUIDE.md#background)

Paper copy reads public data and sends no orders. It uses the trader’s reported average fill prices, so simulated slippage is zero. Public fills can arrive late or be missing. Fees, funding and liquidation are excluded.

<details>
<summary><b>Want to compare more traders?</b></summary>

Choose **Add more** and paste one ID or link per line. From the fourth trader onward, users who have starred CopyDesk can verify their GitHub account to remove the list limit. CopyDesk only checks the Star. It never stars on your behalf or saves a token. Verification ends when you quit. History stays available.

Each batch covers up to three traders, with a one-minute wait between batches. Longer lists refresh less often. Searching and sorting only change the display. Pause and open **Manage list** to change the sync order.

[Verification and list management](docs/GUIDE.md#paper) · [Device login preview](docs/paper-star-en.png)

</details>

<details>
<summary><b>How much paper P&L is realized?</b></summary>

Give each trader **1,000 USDT in paper funds**. In the [paper workspace](docs/trials-en.png), North Pier has closed trades for a 49 USDT gain. River 07 has realized a 9 USDT loss and is down another 15.50 USDT on open positions.

Select a trader and open **Balance** to see when each exit changed the realized balance. Switch to **Positions** to see what is still at risk.

</details>

<a name="binance"></a>
<a name="binance-copy-multiplier"></a>
<a name="sizing"></a>

### How much will Binance copy?

**What if the trader only withdraws funds?** The Binance source build saves the wallet estimate first observed for each entry. A balance change alone cannot increase an existing batch's catch-up target. Public balances do not reveal the cause of a change. [Sizing limits](docs/GUIDE.md#entry-basis)

**The copy multiplier sets the target position. Order leverage affects the margin required.** Suppose proportional sizing gives a 1,000 USDT position. At a 1× copy multiplier, moving from 10× to 20× leverage reduces estimated initial margin from 100 to 50 USDT. The target stays at 1,000 USDT.

| Copy multiplier · Target size | Order leverage · Estimated margin |
| :---: | :---: |
| [![A 2× copy multiplier targets 2,000 USDT](docs/adjust-copy-en.png)](docs/adjust-copy-en.png) | [![A 1× copy multiplier with 20× leverage](docs/adjust-leverage-en.png)](docs/adjust-leverage-en.png) |

Contract limits, account tiers, available margin and risk controls can change the order that gets submitted. [See examples of lower leverage, reduced size and skipped orders](docs/GUIDE.md#sizing).

<a name="review-binance-entries-in-the-source-build"></a>

### Why did I miss an entry?

Open **Trade Events → Entry gaps**, select a signal and press `Enter`. Say the target was 1 unit, available margin allowed an order for 0.6 and only 0.35 filled before cancellation. That signal appears under both **Reduced** and **Partial**.

| [Filter by reason](docs/entry-gaps-en.png) | [Trace an order](docs/entry-timeline-en.png) |
| :---: | :---: |
| [![Filter entry gaps by contract and category](docs/entry-gaps-en.png)](docs/entry-gaps-en.png) | [![Timeline from first observation to verified order status](docs/entry-timeline-en.png)](docs/entry-timeline-en.png) |

<a name="okx-gallery"></a>

## OKX · From public positions to your fills

Press `Ctrl+8` and choose **Load Traders** to browse [public positions](docs/okx-positions-en.png) and recent exits without an API key. Connect your account to see [copy P&L by trader](docs/okx-pnl-en.png) and group [partial fills](docs/okx-fills-en.png) by order.

**New in the source build**

| Question | Where to look |
| --- | --- |
| Is the trader still profitable without the largest win? | [Trader profile](docs/GUIDE.md#okx-profile) breaks down P&L, losing streaks and holding times by currency. |
| What if I started copying today? | [Paper tracking](docs/GUIDE.md#okx-review) follows newly observed public USDT perpetual positions and waits for confirmed exits. Pause, resume or export a CSV. |
| Which trades would I miss if I doubled my entry size? | [Replay and size comparison](docs/GUIDE.md#okx-sizes) compares drawdowns, capital used and skipped entries on the same public exits. |
| Why do my positions differ from the trader’s? | Compare [positions](docs/okx-holdings-en.png) by contract and side. Double-click an [open order](docs/okx-pending-en.png) to inspect loaded fills. Both views include manual trades. |
| How concentrated are my positions? | **My Positions → Risk Center** checks concentration and distance to liquidation on each refresh. |

Paper tracking and replay run locally and place no orders. Filters narrow the ledger and its subtotal while the equity curve keeps the whole session.

> [!IMPORTANT]
> **Binance copying runs on your computer. OKX native copying runs at the exchange.** Quitting CopyDesk interrupts local monitoring. Submitted orders may still fill, and OKX copying continues. Live execution has not been verified end to end. Read the [account and risk guide](docs/GUIDE.md#accounts) before connecting.

<a name="notifications"></a>

## Messaging bots and email alerts

The source build lets you route different events to each bot or inbox.

| Destination | What to connect |
| --- | --- |
| QQ bot · personal WeChat | Link an account in PushPlus and enter your personal token. |
| DingTalk · WeCom group bots | Paste the bot webhook. DingTalk also supports signing. |
| Email | Use your own SMTP server over TLS and an app password. |

All channels start off. Group members can read bot messages. Alerts are outbound only and cannot place trades.

Open **Settings → General → Configure notifications**. Choose lead activity, account activity, risk or copy status, send a test and enable your destinations. A public lead signal is separate from your own fill. OKX fill alerts require auto-refresh on the Account Fills page.

[Preview sample alerts](https://kingccawa.github.io/CopyDesk/?lang=en#notifications) · [Setup and privacy](docs/GUIDE.md#notifications)

<a name="star-studio"></a>

## Star Sea Studio and share cards

In the source build, click the wave icon in the title bar. After a read-only GitHub Star check, choose Star Sea or press `F11` for focus mode. Light, dark and classic cards remain available without verification. Quitting restores your regular theme.

| [Star Sea](docs/star-night-en.png) | [Aurora](docs/star-aurora-en.png) |
| :---: | :---: |
| [![Star Sea live poster sample](docs/star-night-en.png)](docs/star-night-en.png) | [![Aurora live poster sample](docs/star-aurora-en.png)](docs/star-aurora-en.png) |

These examples use fictional data. The [Binance live poster](docs/GUIDE.md#live-share) tracks net equity during the session, including open P&L and transfers. It hides amounts, traders and contracts. OKX cards show amounts and the trading environment. Turn off the artwork or choose **Date only** before exporting.

[Preview the styles](https://kingccawa.github.io/CopyDesk/?lang=en#star-studio) · [Offline use and defaults](docs/GUIDE.md#star-studio) · [Classic card](docs/live-poster-en.png)

<a name="dev"></a>

## Documentation

[Explore the interactive ledger](https://kingccawa.github.io/CopyDesk/?lang=en#demo) · [Try the position calculator](https://kingccawa.github.io/CopyDesk/?lang=en#sizing) · [Source architecture in Chinese](docs/ARCHITECTURE.md)

- [User guide](docs/GUIDE.md) · [Binance testnet checks in Chinese](docs/TESTNET.md) · [Operations and recovery in Chinese](docs/TERMINAL.md)
- [Run from source and test offline](docs/GUIDE.md#dev) · [Changelog](CHANGELOG.md) · [Report an issue](https://github.com/KingCCawa/CopyDesk/issues)
- [MIT license](LICENSE) · [Third-party notices](THIRD-PARTY.md)

Press `F1` for the offline guide or `Ctrl+K` to find a feature. Remove keys, account IDs and order details before sharing a report.

## Star History

<a href="https://www.star-history.com/?repos=KingCCawa%2FCopyDesk&amp;type=date&amp;legend=top-left">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/chart?repos=KingCCawa/CopyDesk&amp;type=date&amp;theme=dark&amp;legend=top-left">
    <img alt="CopyDesk GitHub stars over time" src="https://api.star-history.com/chart?repos=KingCCawa/CopyDesk&amp;type=date&amp;legend=top-left" width="100%">
  </picture>
</a>
