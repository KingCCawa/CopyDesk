<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="desktop/icon.svg">
  <img src="desktop/icon-light.svg" width="96" height="96" alt="CopyDesk">
</picture>

# CopyDesk

### Follow traders, check fills and get alerts.

**A desktop copy trading workspace for Binance Futures and OKX perpetuals.**<br>Compare paper portfolios and review fills. Public data and paper copy need no API key.

**[Connect messaging bots](docs/GUIDE.md#notifications)** · QQ bot via PushPlus · DingTalk and WeCom group bots<br>Also receive alerts on personal WeChat via PushPlus or by email via SMTP.

[![CopyDesk v1.1.0](https://img.shields.io/badge/release-v1.1.0-DFC08C?labelColor=24272B)](https://github.com/KingCCawa/CopyDesk/releases/tag/v1.1.0) [![Windows x64](https://img.shields.io/badge/Windows-x64-176DC1?labelColor=24272B)](#install) [![macOS Apple silicon & Intel](https://img.shields.io/badge/macOS-Apple%20silicon%20%2B%20Intel-51555C?logo=apple&logoColor=white&labelColor=24272B)](#install) [![Linux x86_64](https://img.shields.io/badge/Linux-x86__64-51555C?logo=linux&logoColor=white&labelColor=24272B)](#install) [![MIT](https://img.shields.io/badge/license-MIT-398471?labelColor=24272B)](LICENSE)

**[Website & demo](https://kingccawa.github.io/CopyDesk/)**　·　[Download](#install)　·　[Alerts](#notifications)　·　[Quick start](#start)　·　[User guide](docs/GUIDE.md)　·　[Issues](https://github.com/KingCCawa/CopyDesk/issues)　·　[简体中文](README.zh-CN.md)

<a href="docs/live-poster-en.png"><img src="docs/live-poster-en.png" width="840" alt="Binance live copy equity poster with illustrative data"></a>

<sub>Live copy poster · Illustrative data · v1.1.0　·　<a href="docs/GUIDE.md#live-share">How to export</a>　·　<a href="https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-Screenshots.zip">Offline screenshots</a></sub>

</div>

## How do I read the live chart?

The [live copy poster](docs/GUIDE.md#live-share) shows changes in net equity during the current Binance live copy session, including open P&L. Transfers also affect this curve. It hides amounts, trader names and markets. The chart above illustrates the layout with fictional values.

## How much paper P&L is realized?

Give each trader **1,000 USDT in paper funds**. In the [paper workspace](docs/trials-en.png), North Pier has closed trades for a 49 USDT gain. River 07 has realized a 9 USDT loss and is down another 15.50 USDT on open positions.

Select a trader and open **Balance** to see when each exit changed the realized balance. Switch to **Positions** to see what is still at risk.

<a name="install"></a>

## Download CopyDesk

| Windows | macOS | Linux |
| :---: | :---: | :---: |
| [x64 installer](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-Windows-x64-Setup.exe) | [Apple silicon](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-macOS-arm64.dmg) · [Intel](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-macOS-x86_64.dmg) | [DEB](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-Linux-amd64.deb) · [tar.gz](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-Linux-x86_64.tar.gz) |

Python and Qt are bundled. Windows builds are unsigned. Mac builds are ad hoc signed without Apple notarization. Your system may block the first launch.

[Release notes](https://github.com/KingCCawa/CopyDesk/releases/tag/v1.1.0) · [SHA-256 checksums](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/SHA256SUMS.txt) · [Windows source update](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-Windows-Source-Update.zip) · [Upgrade guide](docs/GUIDE.md#upgrade)

<a name="start"></a>

## Try paper copy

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

## Starlight Studio

In the **source build**, open the sparkle in the title bar. One read-only GitHub Star verification unlocks the midnight-blue desktop, **F11** focus mode and two extra share-card styles for this session. You can also hide the time of day before sharing. Light, dark and classic exports remain available without verification.

[![Starlight desktop with sample OKX P&L](docs/star-workspace-en.png)](https://kingccawa.github.io/CopyDesk/#star-studio)

[Preview both card styles](https://kingccawa.github.io/CopyDesk/#star-studio) · [Using Studio offline and restoring defaults](docs/GUIDE.md#star-studio)

<a name="binance"></a>
<a name="binance-copy-multiplier"></a>
<a name="sizing"></a>

## How much will Binance copy?

**What if the trader only withdraws funds?** The Binance source build saves the wallet estimate first observed for each entry. A balance change alone cannot increase an existing batch's catch-up target. Public balances do not reveal the cause of a change. [Sizing limits](docs/GUIDE.md#entry-basis)

**The copy multiplier sets the target position. Order leverage affects the margin required.** Suppose proportional sizing gives a 1,000 USDT position. At a 1× copy multiplier, moving from 10× to 20× leverage reduces estimated initial margin from 100 to 50 USDT. The target stays at 1,000 USDT.

| Copy multiplier · Target size | Order leverage · Estimated margin |
| :---: | :---: |
| [![A 2× copy multiplier targets 2,000 USDT](docs/adjust-copy-en.png)](docs/adjust-copy-en.png) | [![A 1× copy multiplier with 20× leverage](docs/adjust-leverage-en.png)](docs/adjust-leverage-en.png) |

Contract limits, account tiers, available margin and risk controls can change the order that gets submitted. [See examples of lower leverage, reduced size and skipped orders](docs/GUIDE.md#sizing).

<a name="review-binance-entries-in-the-source-build"></a>

## Why did I miss an entry?

Open **Trade Events → Entry gaps**, select a signal and press `Enter`. Say the target was 1 unit, available margin allowed an order for 0.6 and only 0.35 filled before cancellation. That signal appears under both **Reduced** and **Partial**.

| [Filter by reason](docs/entry-gaps-en.png) | [Trace an order](docs/entry-timeline-en.png) |
| :---: | :---: |
| [![Filter entry gaps by contract and category](docs/entry-gaps-en.png)](docs/entry-gaps-en.png) | [![Timeline from first observation to verified order status](docs/entry-timeline-en.png)](docs/entry-timeline-en.png) |

<a name="okx-gallery"></a>

## OKX

In the source build, **Activity Feed → Trader profile** shows dependence on the largest win, P&L without it, loss streaks and typical holding time by currency. Add optional BTC context or inspect net increases observed across refreshes. [Sample limits](docs/GUIDE.md#okx-profile)

**Paper replay → Compare sizes** (source build) replays the same trades at several entry sizes. See how much of the P&L difference comes from sizing and which trades were skipped when funds ran low. [Worked example](docs/GUIDE.md#okx-sizes)

In the source build, open **Paper watch** or **Paper replay** and double-click a row to focus on one contract. Filter by exit result or skip reason. The realized subtotal and records CSV cover matching rows. The equity chart and equity CSV still cover the full session. You can pause and resume Paper watch.

**Activity Feed → Paper watch** tracks newly observed public USDT perpetual positions without API keys. It reserves virtual funds until explicit exits. See [tracking limits and CSV export](docs/GUIDE.md#okx-review) in the current source build.

In the source build, **Activity Feed → Paper replay** uses public closes with adjustable capital and entry size, without API keys. **My Positions → Risk Center** checks liquidation gaps and contract concentration on each account refresh. Both views export CSV and never place orders.

In the source build, open **Activity Feed → Close analysis** to review public outcomes by contract and side. **Copy P&L chart → Share P&L** exports a PNG of one trader’s P&L change with the environment and amounts visible, without their name or code.

**New in source** — [My Positions](docs/okx-holdings-en.png) and [Open Orders](docs/okx-pending-en.png). Compare your positions with a trader’s public snapshot by contract and side. Double-click an open order to check loaded fills. Both views are read-only and include manual trades.

Track [copy P&L by trader](docs/okx-pnl-en.png), [group executions by order](docs/okx-fills-en.png) and export filtered rows. See the [review guide](docs/GUIDE.md#okx-review).

Press `Ctrl+8` and choose **Load Traders** to browse public positions and recent exits without an API key. Connect your account to compare the trader’s activity with your own fills.

| [Public positions](docs/okx-positions-en.png) | [Your copy P&L](docs/okx-pnl-en.png) |
| :---: | :---: |
| [![Open positions for an OKX lead trader](docs/okx-positions-en.png)](docs/okx-positions-en.png) | [![OKX account results filtered by trader](docs/okx-pnl-en.png)](docs/okx-pnl-en.png) |

> [!IMPORTANT]
> **Binance copying runs on your computer. OKX native copying runs at the exchange.** Quitting CopyDesk interrupts local monitoring. Submitted orders may still fill, and OKX copying continues. Live execution has not been verified end to end. Read the [account and risk guide](docs/GUIDE.md#accounts) before connecting.

<a name="dev"></a>

<a name="notifications"></a>

## Messaging bots and email alerts

| Destination | What to connect |
| --- | --- |
| QQ bot · personal WeChat | Link an account in PushPlus and enter your personal token. |
| DingTalk · WeCom group bots | Paste the bot webhook. DingTalk also supports signing. |
| Email | Use your own SMTP server over TLS and an app password. |

All channels start off. Group members can read bot messages. Alerts are outbound only and cannot place trades.

Open **Settings → General → Configure notifications**. Choose lead activity, account activity, risk or copy status, send a test and enable your destinations. A public lead signal is separate from your own fill. OKX fill alerts require auto-refresh on the Account Fills page.

[Preview sample alerts](https://kingccawa.github.io/CopyDesk/#notifications) · [Setup and privacy](docs/GUIDE.md#notifications)

## Documentation

[Explore the interactive ledger](https://kingccawa.github.io/CopyDesk/#demo) · [Try the position calculator](https://kingccawa.github.io/CopyDesk/#sizing) · [Source architecture in Chinese](docs/ARCHITECTURE.md)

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
