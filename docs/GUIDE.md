# CopyDesk user guide

[Back to CopyDesk](../README.md) · [简体中文](GUIDE.zh-CN.md)

[Install](#install) · [Quick start](#start) · [Paper copy](#paper) · [Sizing](#sizing) · [Execution review](#review) · [Notifications](#notifications) · [Accounts and risk](#accounts) · [OKX](#okx) · [Development](#dev)

> [!IMPORTANT]
> **Binance copying runs on your computer. OKX Copy Trading runs at the exchange.** Quitting CopyDesk interrupts local monitoring. Submitted orders can still fill, and an active OKX copy relationship continues until you stop it at OKX.

<a name="install"></a>

## Install CopyDesk

CopyDesk v1.1.0 adds [notifications](#notifications), [background paper copy](#background) and [OKX review](#okx-review). It includes [paper copy](#paper), [sizing and leverage controls](#sizing) and bilingual offline guides.

Choose a platform below or see the [v1.1.0 release](https://github.com/KingCCawa/CopyDesk/releases/tag/v1.1.0). Python and Qt are bundled. Open CopyDesk directly after installation.

| Platform | Download | Launch |
| --- | --- | --- |
| Windows x64 | [Setup EXE](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-Windows-x64-Setup.exe) | Run Setup, then open CopyDesk from Start or the desktop |
| Mac · Apple silicon | [ARM64 DMG](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-macOS-arm64.dmg) | Open the disk image and drag CopyDesk to Applications |
| Mac · Intel | [Intel DMG](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-macOS-x86_64.dmg) | Same steps. Check About This Mac to identify your processor |
| Linux x86_64 | [DEB](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-Linux-amd64.deb) · [tar.gz](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-Linux-x86_64.tar.gz) | Open the DEB with the Debian / Ubuntu software installer, or extract the tar.gz and launch CopyDesk on a compatible desktop |

Check downloads against [SHA256SUMS.txt](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/SHA256SUMS.txt). Windows builds are unsigned. Mac builds are ad hoc signed without Apple notarization. Your OS may block first launch.

**Start with Paper copy or public data.** Live execution has not been verified end to end with live accounts.

<a name="upgrade"></a>

**Launching with start-gui.bat?** The EXE uses a separate profile. To update your source folder, review open orders and stops, close CopyDesk and extract the [Windows source update](https://github.com/KingCCawa/CopyDesk/releases/download/v1.1.0/CopyDesk-Windows-Source-Update.zip) to a separate folder. Drag your existing CopyDesk folder onto `update-copydesk.bat`. Requires Python 3.12. Clean Git checkouts on main use a fast-forward from GitHub. Other source folders get a backup of replaced files alongside the project. Your settings, credentials, logs and databases stay in place. Run `start-gui.bat` afterwards. Hover over the logo to check the version and path.

<details>
<summary><b>Upgrading from a source checkout or moving to another computer</b></summary>

Review open orders, positions and protective stops before interrupting monitoring. Disable auto-start in the old copy and exit all instances. A source checkout stores data in its project folder. Installed copies use the following locations.

| Platform | Profile folder |
| --- | --- |
| Windows | `%LOCALAPPDATA%\CopyDesk` |
| macOS | `~/Library/Application Support/CopyDesk` |
| Linux | `$XDG_DATA_HOME/copydesk`, defaulting to `~/.local/share/copydesk` |

1. Back up `.env`, `gui-config.json`, `paper-trials.json`, any paper recovery backups, all `state*.db*` files including matching WAL and SHM files, and any logs you need. Treat all copies as private.
2. Before first launch, copy the backup into an empty profile folder. The app does not scan your machine for previous installations. Keep existing profiles separate to avoid mixing accounts.
3. Check the account, lead trader, mode, monitoring preferences and positions. Run only one copy per account. Source and installed versions have separate locks. Disable auto-start before uninstalling. Your profile remains on disk.

</details>

<a name="start"></a>

## Quick start

A new profile opens the welcome screen in Simplified Chinese. Choose **简体中文** or **English** to set the workspace language. The welcome screen and workspace switch immediately, and CopyDesk remembers your choice on restart. Press **Esc** to skip the invitation. Existing profiles keep their language and skip the welcome screen.

If CopyDesk helps you, you can [star the project on GitHub](https://github.com/KingCCawa/CopyDesk). The same link is available in the **F1** guide. It opens the project in your browser, where you can choose **Star**.

| Welcome | Quick navigation |
| :---: | :---: |
| [![Welcome screen with an optional GitHub link](welcome-en.png)](welcome-en.png) | [![Quick navigation filtered to OKX pages](quick-nav-en.png)](quick-nav-en.png) |

Click the magnifying glass in the title bar or press **Ctrl+K** (**⌘K** on macOS). Try “copy quality”, “leverage” or “OKX”. Use **↑ / ↓** to select a result and **Enter** to open it. Navigation only opens pages or focuses settings. It never places orders.

**Current source build** · Search for “QQ”, “SMTP”, “OKX fills” or “background paper copy” to jump directly to the relevant settings or workspace.

Click a table and press **Ctrl+F** (**⌘F** on macOS). Enter words such as `BTC Long` to match multiple fields on a row. **Enter** and **Shift+Enter** move between matches. **Esc** closes search. Searching does not filter rows or change exports. Right-click to copy a cell, copy the row with or without headers, or reset column widths. **Ctrl+Shift+C** (**⌘⇧C** on macOS) copies the current row in visible column order. Check for private details before sharing.

Click **EN** in the top bar to switch CopyDesk to English, or choose **运行配置 → 偏好设置 → 界面语言 → English**. Click **ZH** to switch back. Your choice is saved immediately. Some diagnostics and exchange messages may stay in their original language. Screenshots use offline examples.

Click the sun or moon in the title bar to switch between the [light](adjust-light-en.png) and [dark](binance-setup-en.png) themes. The logo switches with the theme. The [light icon](../desktop/icon-light.svg) has a white background.

<a name="star-studio"></a>

## Star Sea Studio

In the source build, click the wave icon beside the theme button or search for **Star Sea** with **Ctrl+K**. The studio reuses the read-only GitHub Star check from paper copy. Verify once per app session. CopyDesk never stars on your behalf or stores an access token. A first check needs a connection. Once verified, the appearance tools work offline until you quit. A failed or cancelled check leaves the standard themes and classic exports available.

- **Star Sea** adds a coastal panorama beside the account summary and updates the logo, dialogs and charts while keeping your gain/loss color convention. Click the sun or moon to return to your previous theme.
- **Focus** hides navigation and the Binance parameter panel. Monitoring and copy controls move above the Binance work area. **Ctrl+K** (⌘K on macOS) still navigates. Use **F11** or the focus icon to restore the previous layout. Opening a parameter via search exits focus. This never starts or stops a trading session.
- **Share cards** work with Binance live equity, paper returns and OKX copy P&L. Choose [Star Sea](star-night-en.png), [Aurora](star-aurora-en.png) or Classic in the preview. Switch off the artwork or select **Date only** to hide the time of day. The image still shows dates and the trading environment. OKX amounts remain visible. Review before copying or saving the PNG.

**Restore defaults** returns to the previous standard theme and classic cards with full timestamps. Quitting also clears the verification and appearance choices. The screenshots use synthetic data.

## Binance

### Monitor a Binance trader

1. Select **Binance → Select Trader → Browse Traders**. Search by nickname, double-click a result, or paste a Binance Futures profile URL or numeric portfolio ID. Confirm the ID and click **Apply Trader**.
2. Choose **Public monitor** and click **Monitor**. View public positions, trade events and alerts without an API key. Public fills still update if the balance is unavailable. Exposure then shows a dash. This mode does not simulate fills or submit orders. For virtual funds, open **Copy P&L → Paper copy**.
3. To trade, stop monitoring, connect an account and explicitly select Testnet or Live. Check the [copy multiplier and order leverage](#sizing) and **Settings → Limits**. Save changes, start monitoring and wait for a fresh sync before using **Review & start**. Live submits real orders.

Older `dry-run` profiles open in Public monitor. They never switch automatically to Testnet or Live. Old ledgers are not imported into Paper copy.

If old paper orders block an account change, stop monitoring, select **Public monitor** and review the ledger before choosing **Archive old paper orders** in the parameters panel. Archiving keeps a local snapshot and P&L history without contacting the exchange. If your profile is missing or identifies a different trader, CopyDesk keeps the ledger’s trader ID and pauses automatic monitoring, including at system startup. Review the ID and settings before resuming.

Public records can arrive late or have gaps. Entries must still be open and within the configured time window, which defaults to 240 seconds. A reconciliation difference alone does not trigger a trade.

| [Binance · Account setup](binance-setup-en.png) | [Binance · Copy multiplier](binance-multiplier-en.png) |
| :---: | :---: |
| <a href="binance-setup-en.png"><img src="binance-setup-en.png" width="100%" alt="Binance · Account setup"></a> | <a href="binance-multiplier-en.png"><img src="binance-multiplier-en.png" width="100%" alt="Binance · Copy multiplier"></a> |

<a name="paper"></a>

### Paper copy with zero slippage

Go to **Copy P&L → Paper copy**. Set the same starting USDT for each trader. Paste Binance links or IDs, or use **Browse**. Choose **From now** for orders created after tracking starts, or **Recent orders** to include whatever history is visible. Click **Start paper copy**. Paper copy reads public data independently of your main trader. No API keys or real orders are involved.

**No login is needed for the first three traders**, even if you start with one. Select **Add more** and enter one Binance link or ID per line. For a fourth trader or more, verify your existing [CopyDesk](https://github.com/KingCCawa/CopyDesk) Star to remove the fixed headcount limit. Cancel verification to keep editing. Batches cover up to three traders, with a one-minute wait after each batch. Longer lists update less often and may miss signals.

- **Device login**. Configured builds show a [device code and countdown](paper-star-en.png). Enter only the code from your own window at [GitHub's device page](https://github.com/login/device). The example code is invalid.
- **Local verification**. If the build has no configured GitHub App, install [GitHub CLI](https://cli.github.com/) and run `gh auth login --hostname github.com` in a terminal. Check again in the dialog, then choose **Verify with GitHub CLI**. CopyDesk only [checks your Star status](https://docs.github.com/en/rest/activity/starring#check-if-a-repository-is-starred-by-the-authenticated-user). It never stars for you or saves a GitHub token.
- **Restart and reorder**. Verification lasts until exit. Paper copy restarts paused with all history available. You can sync the first three traders again without verification. Pause and open [Manage list](paper-list-en.png) to change their order or remove a trader. Confirming removal deletes that trader’s local paper history and keeps everyone else’s records.

Paper copy scales quantities by starting capital divided by the trader’s first observed equity. Simulated entries and exits use the published average price. Price slippage is zero by construction. Fees, funding, lot sizes, margin limits and liquidations are excluded. A blank total indicates missing data. Drawdown only tracks realized P&L.

With two or more traders, search by name or ID and click a column to sort. Click again to reverse the order. Missing values stay at the bottom. Filtering and sorting leave the sync list and weekly report unchanged. Select a trader to review their results.

- **Balance** plots starting capital plus realized P&L by public order time. Hover or use the arrow keys to inspect individual exits. This excludes open P&L. Win rate counts profitable exits as a share of matched exits.
- **7D P&L** groups matched exits by contract and side. Each trader's unrealized P&L uses prices from their own sync.
- **Export CSV** saves all retained paper fills for the selected trader, including local time offsets, quantities, prices, amounts and cumulative returns. A return of `0.05` means 5%. The file omits names and IDs but contains amounts. Keep it private. **Copy weekly report** hides both identities and amounts.

Public records can have gaps. Resuming may include orders from a pause. After the initial sync, each trader keeps the original equity used to size paper fills. Later updates only need public orders and prices.

**Recovering local history**. If some entries in `paper-trials.json` are damaged, choose **Back up and recover** before starting. Check the counts and confirm to save a copy of the original as `paper-trials.json.*.bak` and restore intact traders in order. If the list is ambiguous or unreadable, the original stays untouched. New data in that case lasts only for this session.

[Paper copy comparison with sample data](trials-en.png)

<a name="background"></a>

#### Background paper copy

In Binance public monitoring, set up a list and starting balance under **Copy P&L → Paper copy**. Switching to live or testnet replaces that tab with **Status**. An active paper session keeps its own schedule and ledger. Switching modes never converts paper positions into real orders.

- Open **Settings → General → Background paper copy** to check the active count, pause, resume or manage paper portfolios in a separate window. Ctrl+K also finds “background tasks”. Live copying can remain active.
- Closing the paper window leaves sync running. Choose **Pause paper copy** to stop it independently. Quitting the app stops local tasks. Resume paper sync manually after restarting.
- **Status** shows execution mode, copying, sync, pending entries, cancel retries, residuals and risk locks. An unknown count appears as a dash when account data is missing, stale or failed. **Copy summary** includes time, status and counts. It excludes credentials, IDs, symbols and amounts. This view cannot authorize orders or replace the start review.

<a name="insights"></a>

#### Analyze and share

Select a trader with paper fills and click **Analyze and share** next to the details. Reopen the dialog for a fresh local snapshot. Choose 7, 30 or 90 days, or all available history.

- **Trader profile** counts each matched exit, including partial exits. Holding time averages the age at each exit using quantity-weighted entry times. Profit factor divides gross profits by absolute gross losses. A dash indicates missing data or an undefined ratio. Entry shares use notional value. Adverse adds are long entries below the average entry price or short entries above it.
- **Compare** adds up to two peers. The chart uses the latest start and earliest end across traders, then applies the trailing period. Return divides realized P&L in that window by the original paper balance. Drawdown measures the decline from the peak of starting capital plus realized P&L in the window. Histories may have gaps. Traders without matched exits have no line.
- **Poster** hides names, IDs, markets and amounts. The QR links only to the project repository. Review the visible dates and performance curve before copying or saving the PNG. No image is uploaded.

[Paper poster](paper-poster-en.png) · [Interactive demo](https://kingccawa.github.io/CopyDesk/#demo)

The website uses fictional data and a demo-only fee toggle. Desktop charts use zero-slippage paper fills and exclude fees, funding, floating P&L and liquidation. Simulated results do not predict live results.

<a name="live-share"></a>
#### Binance live copy poster

In the Binance live P&L view, choose a period, click **Share live chart**, review the preview and choose **Copy image** or **Save PNG**. Export requires two verified live copy samples and a positive starting value. Public monitoring, testnet and paper histories are excluded.

The interval ends at the last sample and includes up to 20,000 points from this session. Restarting copy, switching traders or quitting clears this buffer. Times are local. The chart uses the workspace capital basis plus open P&L. Transfers can affect the change, so it cannot be attributed solely to a trader. Maximum drawdown measures the largest percentage decline from a preceding peak.

[View the layout with illustrative numbers](live-poster-en.png). The PNG excludes account details, trader names, symbols and amounts. The QR links to the project repository. CopyDesk does not upload the image.

<a name="binance-copy-multiplier"></a>
<a name="sizing"></a>

### Copy multiplier and order leverage

**Leave the copy multiplier at 1× to follow the trader in proportion to your capital.** Order leverage changes estimated initial margin. It does not multiply your target quantity.

| Copy multiplier · 0.1–10× in 0.1× steps | Order Leverage · whole numbers from 1× to 125× |
| :---: | :---: |
| [![Light theme with a 2× multiplier targeting 2,000 USDT](adjust-copy-en.png)](adjust-copy-en.png) | [![Dark theme with 20× leverage and a 1,000 USDT target at 1× copying](adjust-leverage-en.png)](adjust-leverage-en.png) |

1. Press **Ctrl+B** to open **Binance Settings** on the right. Both controls are locked while copying. Stop copying before editing them.
2. Click a value. Type above the slider, drag the thumb, select a preset or use **− / +**. Press **Enter** to apply the edit or **Esc** to discard it.
3. Click **Save Config**, wait for a fresh sync, then select **Review & start**. Saving leaves existing positions and orders in place. A higher target may trigger catch-up orders when copying resumes.

#### Why the dialogs show 1,000 USDT

Both dialogs use a fixed example. Suppose the trader has a 1,000 USDT wallet and a 10,000 USDT position. With a capital basis of 100 USDT, your proportional target at the same price is 1,000 USDT.

| Copy multiplier | Order leverage | Target notional | Est. initial margin |
| ---: | ---: | ---: | ---: |
| 1× | 20× | 1,000 USDT | 50 USDT |
| 1× | 100× | 1,000 USDT | 10 USDT |
| 2× | 20× | 2,000 USDT | 100 USDT |

**Target quantity = eligible trader quantity × (your capital basis ÷ trader wallet balance) × copy multiplier.** CopyDesk rounds down to the contract lot size. Reductions follow the fraction the trader closes. At the same size, higher leverage reduces the initial margin buffer on isolated positions. Larger positions magnify both gains and losses.

<a name="entry-basis"></a>

**Balance changes in the Binance source build**. Public data cannot verify a trader's transfers. CopyDesk saves each batch's first observed wallet estimate locally and refreshes the balance on new entry signals. With your capital and settings unchanged, a 0.05 BTC target remains 0.05 if the lead balance halves without a new trade. An equal new entry at the lower estimate adds 0.10 BTC for a combined 0.15 BTC. Partial exits preserve the blended ratio. Older installations can only use the last saved balance and current estimate when batch history is missing.

Public fills can arrive late or be incomplete. Wallet estimates depend on visible positions and marks. Signal age, your equity, risk limits, pending orders and fills still matter. This does not control OKX native copying or cancel orders already sent.

[See the synced portfolio estimate](binance-multiplier-en.png) · The side panel uses visible positions, including some that may be too old to copy. Here, 5× copying targets 450 USDT. At 2× leverage, estimated margin is 225 USDT, above the 100 USDT budget. The estimate for a 1% adverse move on each position excludes fees and funding and does not predict liquidation.

#### When a contract has a lower leverage cap

**Testnet and Live** check the account’s tier for the contract and projected position value. Your own leverage limit under **Settings → Limits** still applies. A setting above that limit prevents copying from starting.

| Situation | What CopyDesk does |
| --- | --- |
| No position, 100× requested, 20× allowed | Recalculates margin at 20× for this symbol only. The global setting stays at 100×. |
| Existing position in the same direction | Keeps its current leverage if compatible. Incompatible positions, outstanding orders on the symbol or unverified tiers or settings block entry. |
| Insufficient margin | Reduces the order to fit, or skips it below the minimum quantity or notional. A market chase cannot exceed the original order’s leverage. |

In **Trade Events → Copy quality**, double-click a direct entry to compare **Configured leverage** with **Submitted leverage**. Check **Event Log** for the reason an order was capped, reduced or skipped.

<a name="review-binance-entries-in-the-source-build"></a>

<a name="review"></a>

### Review Binance entries

[Copy quality (simulation)](copy-quality-en.png) · [Chart (public data)](market-chart-en.png)

In **Trade Events → Copy quality**, double-click a row to inspect the decision, order and available fill details. The app keeps up to 500 direct entry decisions in memory for the current account and trader. Closing the app clears these records. Synthetic top-ups and historical entries are excluded. A dash indicates missing confirmation.

Open **Trade Events → Entry gaps** to filter by contract and category. **All** counts each signal once. Monitoring, covered targets and grouped or closed signals are excluded. Pending orders do not count as unfilled. Missing receipts stay unverified.

Double-click a row or press **Enter** to see the execution timeline. Compare first observation, order request, local return and final verification. An exchange update timestamp does not establish fill time. Reopen the snapshot to refresh it. Press **F1** on either review tab for an example.

For example, a target of 1.2 with 0.2 on the ledger leaves 1.0 to order. If margin limits the order to 0.6 and 0.35 fills before cancellation, the entry appears under both **Reduced** and **Partial**. Later chases and top-ups are separate.

[Entry gaps simulation](entry-gaps-en.png) · [Execution timeline simulation](entry-timeline-en.png)

Click **Export CSV** in **Copy quality** or **Entry gaps** to save the filtered rows as they were when you clicked. Headers use the interface language. Timestamps include the local UTC offset. A blank fill quantity means unknown and zero means verified unfilled. The file omits account, trader and order IDs but contains times, symbols, prices and quantities. Keep it private.

The price study counts sampled mark-price touches during each signal window. It cannot estimate fills or returns.

Double-click an open position or select **Chart & signals** to open public Binance candles. Select **View trade events** to filter the table by contract. The chart shows the trader’s public entries and exits. Use **Refresh chart** for new candles.

## OKX

### Browse OKX without a key

1. Select **OKX → Load Traders** and choose a trader. Alternatively, paste an OKX profile URL or a case-sensitive 16- or 18-character `uniqueCode` and click **Get Positions**.
2. Compare **Open Positions** and **Closed Positions**. The app shows up to 100 recent closes. Missing public fields show a dash. A contract count and a coin quantity use different units.
3. Enable 15-second refresh to hear alerts for new activity after the first snapshot. Switching back to Binance keeps the refresh running. Changing traders or opening a My account page stops public refresh.

<a name="okx-gallery"></a>

### OKX screenshots

Click a screenshot to enlarge it. All data is simulated. Press **F1** on any OKX page to see its example offline.

| [Open positions](okx-positions-en.png) | [Closed positions](okx-history-en.png) |
| :---: | :---: |
| [![Open positions](okx-positions-en.png)](okx-positions-en.png) | [![Closed positions](okx-history-en.png)](okx-history-en.png) |

| [Activity feed](okx-activity-en.png) | [Account fills](okx-fills-en.png) |
| :---: | :---: |
| [![Activity feed](okx-activity-en.png)](okx-activity-en.png) | [![Account fills](okx-fills-en.png)](okx-fills-en.png) |

| [Copy P&L](okx-pnl-en.png) | [Copy settings](okx-settings-en.png) |
| :---: | :---: |
| [![Copy P&L](okx-pnl-en.png)](okx-pnl-en.png) | [![Copy settings](okx-settings-en.png)](okx-settings-en.png) |

### Read OKX activity and account results

| Page | What it shows |
| --- | --- |
| Activity Feed | Public entries and exits with local times, direction, leverage and average price when disclosed. A missing position alone never triggers a close event. |
| [Copy P&L](okx-pnl-en.png) | Active copy relationships. Filter by name or code to see totals for matching traders in one currency. Total, today’s and unrealized P&L are separate OKX fields. |
| Account Fills | Up to 100 perpetual executions from the last 3 days, including manual trades. Filter by contract. Local execution time uses OKX `fillTime`, down to milliseconds. Fees and realized P&L stay separate. No trader attribution is inferred. |

<a name="okx-review"></a>
#### OKX review

<a name="okx-profile"></a>

**Activity Feed → Trader profile** (source build). Query positions first. The profile uses up to 100 returned public closes independently of feed filters. P&L is separated by currency and omitted for unknown units. Top win share divides the largest win by gross wins. Median duration uses valid times only. All closes in a millisecond must be losses to extend a streak. Missing P&L breaks it. Balance changes do not count as trading P&L.

Optional BTC context uses the previous UTC day's Binance BTCUSDT futures move with ±1% thresholds. Missing days remain unmatched. The separate observation view retains up to 200 net increases across consecutive public snapshots at most 60 seconds apart. A falling long average or rising short average suggests adverse scaling. Individual fills cannot be reconstructed. Switching traders clears the observations.

<a name="okx-sizes"></a>

**Paper replay → Compare sizes** (source build). The first row uses your current entry size. Compare it with 5%, 10%, 25%, 50% or 100% of starting capital, or enter a custom amount. Presets round down to whole USDT with a minimum of 1. Duplicate amounts appear once. Each run uses the entire snapshot regardless of table filters. Select a row to see which trades were added or missed. The comparison CSV includes the P&L breakdown. Applying a size changes only the open replay.

For example, two overlapping trades return +10% and −10%. With 100 USDT and 50 per entry, both fit and net P&L is zero. At 60 per entry, only the first fits. Of the 6 USDT gain over the baseline, 1 comes from the larger first trade and 5 from missing the loss. Reversing the trade order changes the result. Drawdown uses realized balances and excludes intratrade fluctuations, fees, funding, slippage and liquidation.

**Filter paper records** — Search by contract and filter by winning, losing or flat exits, or by skip reason. Double-click a row to select its exact contract. Clear the search to remove that filter. Paper watch also filters open positions, pending exits and missing marks. The count, realized subtotal and records CSV reflect matching rows. Summary cards, charts and equity CSV cover the full session.

The last three columns in paper CSV files contain virtual capital, entry notional (both in USDT) and a local timestamp. Match watch records to equity samples by session start. Replay files use the public snapshot time so you can compare different settings on the same data. Trader codes are omitted.

**Data freshness (source build)** — The lower right shows the time since the current view last received data. At 45 seconds the view is marked stale. Public positions, closes and activity share one snapshot. Each account report has its own timer. Failed public queries label retained results, while failed private queries clear the affected report. Press F5 to retry. This timer does not measure exchange latency.

**Paper watch (source build)** — Load a trader and open Activity Feed → Paper watch. Set virtual capital and a fixed notional per entry, then start. No API key is needed.

The equity chart shows the change and maximum drawdown within the latest continuous segment. It starts at virtual capital. Account pages, missing marks, failed queries, a backward clock adjustment or gaps over 45 seconds break the chart without clearing positions or balance. Two valid points resume plotting. **Export equity CSV** includes up to 5,760 recent valid samples from this session with segment numbers, local timestamps and amounts.

- Existing positions are excluded. Only newly observed USDT perpetual entries opened since the local start time qualify. Each reserves its notional at the first observed entry average. No leverage, fees, slippage or liquidation is simulated.
- Paper equity adds open P&L at the latest public mark prices to settled balance. Open gains do not increase available funds. Missing marks, unconfirmed exits or a failed refresh with open positions hide aggregate open P&L and equity. CSV exports separate mark price, open P&L and realized P&L.
- Settlement requires a matching position ID, contract, side and explicit exit price. A missing position stays reserved as Awaiting exit. Short-lived positions between polls, hidden entries or exits outside the history window can be missed.
- Closing the panel keeps 15-second public polling active, even while viewing Binance. Existing public refreshes are reused. Selecting an OKX account page pauses tracking until a public page is selected again. Failed queries preserve prior records. After 2,000 records only existing exits are tracked.
- **Pause paper copy** retains positions, balances, reserved funds and exports. Public refresh can continue separately. A manual pause stays in effect across page changes and queries until you select **Resume paper copy**.
- Editing the link or switching traders pauses tracking. Open **Paper watch paused** to export CSV or copy the original code at the top right. Paste it in Activity Feed and load that trader successfully to resume unless manually paused. The first valid snapshot after any pause skips new entries from the break and settles existing positions only on explicit exits.
- One trader session is kept at a time. To switch, export first, then confirm **Stop and clear**. Quitting also clears the session.

**Paper replay (source build)** — Query a trader and open Activity Feed → Paper replay. This freezes up to 100 public closes regardless of search filters. Enter virtual funds and a fixed entry notional, then press Enter. Each entry reserves funds until exit. Exits release funds before simultaneous entries. Insufficient capital skips an entry. The chart tracks settled balance and its drawdown. Replay uses disclosed USDT perpetual entry and exit prices with zero slippage. It excludes incomplete rows, fees, funding, open positions and liquidation. It neither connects to an OKX demo account nor follows future trades.

**Risk Center (source build)** — Refresh My Positions and click Risk Center. The panel follows My Positions refreshes and covers all positions, including manual trades. The liquidation gap is mark minus estimated liquidation price for longs, reversed for shorts, divided by mark. Contract weight combines both sides by absolute USD notional over the account gross total. Any missing notional disables all weights. Local filters start at a gap of 10% or less and a weight of 50% or more. Flags only includes incomplete rows. Press F5 inside Risk Center to refresh. It follows the 15-second refresh if enabled in My Positions. After 45 seconds a stale badge appears. Failed queries clear figures and disable export until a successful refresh. CSV includes environment, local sample time and both thresholds. This view sends no alerts or orders.

- **Activity Feed → Close analysis** (source build) groups filtered public closes by contract, side and currency. Win rate divides wins by all known outcomes, including flat closes. Missing P&L or currency hides the group total. Export CSV or double-click a contract to return to its events. This sample covers up to 100 public closes and can differ from the 30-day ranking.
- **Copy P&L → Copy P&L chart → Share P&L** (source build) previews a local image after two valid refreshes for the selected trader. Copy or save a PNG showing the change since the first retained sample and the largest decline in currency units. The image shows environment, currency, amounts and times. It omits names and trader codes.

**New in source** — Two read-only account views include manual trades. Enter read credentials for the selected environment in **Account Check**, then press **F5** on the desired page.

- [My Positions](okx-holdings-en.png) shows nonzero perpetual positions by contract, side and margin mode. Gross USD notional sums absolute values. P&L totals require complete figures in one currency. OKX liquidation prices are estimates and can change.
- **Compare positions** — Load a trader in Open Positions, refresh My Positions and click Compare positions. The comparison freezes two separately timestamped snapshots and groups all rows by contract and side, regardless of table filters. Select **One side only** to inspect differences. Unidentifiable public rows are excluded. Missing quantities show as —. Public data can be delayed or hidden, so a difference cannot establish a missed fill.
- [Open Orders](okx-pending-en.png) shows up to 100 regular perpetual orders. Combine side, partial-fill or reduce-only filters with minimum age (5 min, 30 min, 1 h or 1 day). **Oldest first** puts unknown ages last. Age runs from order creation to the last successful local refresh. Missing or future creation times appear under Unknown age. Filled % divides cumulative fills by order size. CSV includes age in seconds, fill percentage and local sample time. Remaining contracts equal size minus cumulative fills. Standalone algo orders are excluded. Manage orders on OKX.
- **View fills** — Double-click a position for loaded fills on the same contract or an order for its exact ID (prefixed with `#`). Press **F5** to update. A missing match does not rule out a fill outside the current window.

- **Copy P&L → Copy P&L chart** shows the selected trader’s cumulative P&L across successful refreshes. Two samples reveal the change and the largest decline from a previous high in the reported currency. The four cards still summarize the filtered table. The chart holds up to 5,760 samples in memory. A failed request, a different relationship or currency, clearing credentials or switching environments resets the affected series.
- **Account Fills → Group by order** supports contract and order ID searches. Fills are grouped by order, contract, side, position side and fee currency. The table shows fill count, total contracts and the contract-weighted average price. P&L and fees stay separate. Missing order IDs remain separate. Only part of an order may be visible in the current window.
- **Export CSV** saves filtered or grouped rows from Copy P&L, My Positions, Open Orders, Account Fills or Activity Feed. Files omit names, trader codes, position IDs and order IDs but still contain times and amounts.

Private reports work without a trader code or active copying. Click **Refresh account** or press **F5**. Optional 15-second refresh stops when you leave the page. After the first successful snapshot on Account Fills, new fills can trigger a sound. Clearing credentials or switching environments clears the reports.

<a name="notifications"></a>

## Notifications

All destinations are off by default. Open **Settings → General → Configure notifications**, or choose **Alerts** in the Binance Activity Feed or the OKX toolbar.

1. Choose a channel and select events. **Current source builds** support separate choices per channel. For example, choose lead activity for WeChat, **Risk only** for DingTalk and **All** for email. A count of 1/4 means one of four event types is selected. The v1.1.0 installers use shared filters. Upgrading preserves that selection for each channel.
2. Enter the details for a channel. **Send test now** immediately sends a generic message to that destination, even while disabled. No exchange key is required. Check actual delivery after the service accepts it.
3. Enable the channel, review the destination list and choose **Save and apply**. Repeat for other channels. To stop alerts, uncheck the channel and save.

In the current source build, **Delivery history** shows up to 50 results in memory, including test messages. Filter by channel or choose **Issues only**. A service can accept a request before actual delivery. History omits message bodies, recipients and credentials and clears on exit.

| Channel | Setup |
| --- | --- |
| QQ | [Bind a QQ bot on PushPlus](https://www.pushplus.plus/doc/channel/qq.html) and enter your personal token. Messages go to your linked account. |
| WeChat | Bind your WeChat account on [PushPlus](https://www.pushplus.plus/doc/guide/api.html) and enter your personal token for official account messages. |
| DingTalk | Enter the full [custom group robot](https://open.dingtalk.com/document/robots/custom-robot-access) webhook. Supply the signing secret if enabled. Include `CopyDesk` in any keyword filter. |
| WeCom | Paste the full [group robot webhook](https://developer.work.weixin.qq.com/document/path/91770). |
| Email | Enable SMTP with your provider. Enter the host, port, sender address and app password. Choose SSL/TLS (default 465) or STARTTLS (default 587). Leave the recipient blank to send to yourself. |

**Events**

- Lead alerts cover public activity after the initial baseline. Check your account separately for actual execution.
- Binance account alerts cover CopyDesk entry orders, repricing, cancellations, timeouts, entry outcomes and manual or copied exits. A position change alone leaves the fill unverified. Risk alerts include protective actions and risk stops. Status alerts cover starting and stopping copy.
- OKX lead alerts require public auto-refresh. Account fills require auto-refresh on the Account Fills page and stop when you leave it. Fills can include unrelated trades. Successful copy starts, edits and stops through the workspace can trigger status alerts.
- Messages use the workspace language and include venue, environment, local notification time, contract and action where applicable. They omit balances, amounts, account and order IDs, and exchange keys. Background paper copy is excluded.

**Privacy and delivery**

PushPlus relays QQ and personal WeChat alerts. Everyone in a robot’s group can read its messages. Email connects directly to the configured SMTP server. Alerts use independent connections outside the trading proxy. Keep tokens, webhook URLs and app passwords private.

Windows saves `notifications.dat` encrypted for the current user by default. Other systems default to session only. Opting into storage there writes owner-only plain text. Uncheck local storage and save to remove the file. Disabling a channel retains its settings. Clear the fields and save to remove credentials.

CopyDesk must be running and observing events. Each destination has a separate queue. Congestion and a two-minute expiry can cause skips. Changing settings or quitting discards pending messages. Requests already sent cannot be recalled. Quotas, network errors and recipient filters can prevent delivery. Verify activity at the exchange.

<a name="accounts"></a>

## Account connections and risk controls

<details>
<summary><b>Binance · Testnet, live orders and position ownership</b></summary>

Stop monitoring before changing accounts. Under **Settings → Account**, select the target environment, enter its API key and secret, then click **Save & Connect**. CopyDesk stores verified Binance credentials locally in `.env`. Select the matching execution mode, save, and wait for both the account and lead trader to sync.

Check the allocation, leverage, per-symbol exposure, total exposure and stop limits. **An allocation of zero uses the full available calculation base. Live mode submits real orders.** Review the confirmation screen every time.

Stopping monitoring also stops local copying. Existing orders and positions can remain open. Review them at the exchange before changing traders or accounts. The close-all action can affect symbols held only manually. For mixed positions in the same direction, check the remaining quantity after closing.

**CopyDesk** checks account fills to distinguish managed positions from manual replacements. Missing IDs, unavailable fills or inconsistent history can block automated actions, including emergency exits. Inspect the exchange directly and retry reconciliation in Risk Center. For an uncertain order, keep the database and look up the original client order ID before taking further action.

Exchange stops are optional on Binance Testnet and Live. A pending request does not prove protection is active. A reduction can cancel the existing stop. Check and restore protection for the remaining position. Review partial exits and unresolved amounts in Risk Center. See [the testnet checklist](TESTNET.md) and [the operations guide](TERMINAL.md) for recovery scenarios in Chinese.

</details>

<details>
<summary><b>OKX · Start, edit or stop exchange-managed copying</b></summary>

Select **OKX → Copy Trading**, verify the trader and environment, and enter the matching key, secret and passphrase. Select **Check Copy Status**. Demo is the default. An unsupported demo request does not switch to live automatically.

[View the OKX settings screen](okx-settings-en.png) or open **F1 → OKX settings** offline.

| Setting | What to enter |
| --- | --- |
| Copy mode | Choose fixed USDT or a multiplier of the trader’s order value. In multiplier mode, click the arrow to open the 0.1–10× slider with 0.1× steps, or type a decimal. Entering `0.5` means half the order value. Submissions must fit both the 0.1–10× range and OKX limits. OKX manages leverage and execution. |
| Margin mode | Isolated is the default. Cross or matching the trader may use shared margin. |
| Contracts | List USDT perpetuals such as `BTC-USDT-SWAP,ETH-USDT-SWAP`. Sync lets OKX add and remove contracts with the trader, ignoring the custom list. |
| Protection | CopyDesk requires a total budget and a total stop loss in USDT. Optional per-order take profit and stop loss use percentages. Enter `10` for 10%. |
| At total stop loss | Close with the trader, manage positions manually or close at market. Market orders can slip. |

For a new relationship, choose **Review & Start**. To edit an active one, select **Load current settings → Review and update** and compare the two summaries. If no total stop loss is set, enter one before submitting. If any settings cannot be loaded safely, manage them on OKX. Existing per-order protection can only be removed on OKX.

Confirm with the complete trader code. The 60-second window includes network time. CopyDesk checks the account and limits again before submitting. Changed settings block the update. After a timeout, check OKX before retrying.

**Live orders use real funds. Total allocation does not guarantee a maximum loss.** To stop copying, recheck the status and confirm the option that keeps existing positions. Manage those positions yourself. Verify timeouts directly at OKX. Binance limits and ledgers do not cover OKX activity.

OKX credentials stay in memory until you change OKX environments, clear credentials or exit. The app uses the global endpoint. Availability depends on your region, account and permissions. Private operations have only been tested with simulated responses. See [OKX API v5](https://www.okx.com/docs-v5/en/#order-book-trading-copy-trading).

</details>

## Alerts and shortcuts

Choose from six locally generated tones in Binance activity or the OKX header. Both views share the same preference. Use the preview button to test your output device. Linux needs one of `pw-play`, `paplay` or `aplay`.

| Shortcut | Action |
| --- | --- |
| Ctrl + 1–7 | Open a Binance page, including activity on 2 and settings on 7 |
| Ctrl + 8 | Return to the last OKX page |
| Ctrl + B | Toggle the Binance parameters panel |
| Ctrl + K | Find pages and settings. Press Esc to dismiss. |
| Enter / Esc | Apply or cancel a slider edit. Save the configuration separately after applying it. |
| F1 | Open the offline guide, data folder or latest release. Copy system info includes only app version, OS, CPU architecture, Qt version and install type |
| F5 | Refresh the current exchange when available |

<details>
<summary><b>Troubleshooting</b></summary>

- **Missing trader** — Check that the profile is public. Use the full trader link instead of an account UID or short URL.
- **Timeout** — Check the clock, proxy and service availability. A public connection test cannot verify private account permissions.
- **Disabled action** — Apply the trader and sync the correct environment. On OKX, refresh the copy status.
- **Pending close** — Inspect the exchange before resuming. A deferred exit may still run after its public record disappears.
- **Auto-start failed** — Read the event log. CopyDesk preserves unrelated startup entries.
- **Collapsed navigation** — Widen the window or hover over an icon.

</details>

<a name="dev"></a>

## Development

Use a Python 3.12 virtual environment in the project root. For a source checkout, run the following commands.

```sh
python -m pip install -r requirements.txt
python -B offline_check.py
python gui.py
```

The offline suite isolates account files and disables external connections. Add `--stress` to replay 10,000 simulated polls with 48 restarts across long and short positions. The separate `run_all.py` tool includes network and account probes.

Build from the current checkout to include the controls shown here. To reproduce the v1.1.0 installers, use the [v1.1.0 source](https://github.com/KingCCawa/CopyDesk/tree/v1.1.0). Install `desktop/requirements.txt` and run `python desktop/build.py` on the target OS. Windows uses Inno Setup 6, macOS uses codesign and hdiutil, and Linux uses dpkg. Packages and checksums appear in `dist/installers/`.

For optional GitHub device sign-in, enable Device Flow for a GitHub App with read-only Starring and Metadata permissions. Set `COPYDESK_GITHUB_CLIENT_ID` to its **public client ID** at runtime or before building. The desktop workflow reads the same repository variable. The packaged value is public. Never supply a secret or token. Without a client ID, verification via GitHub CLI remains available.

[Operations guide (中文)](TERMINAL.md) · [Maintenance](../MAINTENANCE.md) · [Changelog](../CHANGELOG.md) · [Third-party notices](../THIRD-PARTY.md) · [MIT license](../LICENSE)
