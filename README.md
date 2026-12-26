<p align="center"><strong>English</strong>　/　<a href="README.zh-CN.md">简体中文</a></p>

<p align="center">
  <a href="desktop/icon.svg">
    <picture>
      <source media="(prefers-color-scheme: light)" srcset="desktop/icon-light.svg">
      <img src="desktop/icon.svg" width="88" height="88" alt="CopyDesk">
    </picture>
  </a>
</p>

<h1 align="center">CopyDesk</h1>

<p align="center"><strong>Follow Binance Futures and OKX perpetuals from one desktop app.</strong><br>
  Windows　·　macOS　·　Linux
</p>

<p align="center">
  <a href="#install"><strong>Download v0.5.4</strong></a>　·
  <a href="#start">Quick start</a>　·
  <a href="#sizing">Sizing & leverage</a>　·
  <a href="#okx-gallery">OKX gallery</a>　·
  <a href="#dev">Development</a>　·
  <a href="https://github.com/KingCCawa/CopyDesk/issues">Report an issue</a>
</p>

<p align="center">
  <a href="docs/copydesk-en.png"><img src="docs/copydesk-en.png" width="100%" alt="CopyDesk · Simulated account equity and positions"></a>
  <br><sub>Current source · Binance simulation　·　<a href="https://github.com/KingCCawa/CopyDesk/releases/download/v0.5.4/CopyDesk-Screenshots.zip">Download v0.5.4 screenshots</a></sub>
</p>

Track a trader’s entries and exits, check your own fills and compare position sizes. Try Binance with simulated funds or browse public OKX positions without a key. **F1** opens the offline guide.

> [!IMPORTANT]
> **Binance copying runs on your computer. OKX Copy Trading runs at the exchange.** Quitting CopyDesk interrupts local monitoring. Submitted orders can still fill, and an active OKX copy relationship continues until you stop it at OKX.

<a name="install"></a>

## Install CopyDesk

The screenshots show the current source build. To use the new [sizing and leverage controls](#sizing), [run from source](#dev). The v0.5.4 installers below may look different.

Choose a platform below or see the [v0.5.4 release](https://github.com/KingCCawa/CopyDesk/releases/tag/v0.5.4). Python and Qt are bundled. Open CopyDesk directly after installation.

| Platform | Download | Launch |
| --- | --- | --- |
| Windows x64 | [Setup EXE](https://github.com/KingCCawa/CopyDesk/releases/download/v0.5.4/CopyDesk-Windows-x64-Setup.exe) | Run Setup, then open CopyDesk from Start or the desktop |
| Mac · Apple silicon | [ARM64 DMG](https://github.com/KingCCawa/CopyDesk/releases/download/v0.5.4/CopyDesk-macOS-arm64.dmg) | Open the disk image and drag CopyDesk to Applications |
| Mac · Intel | [Intel DMG](https://github.com/KingCCawa/CopyDesk/releases/download/v0.5.4/CopyDesk-macOS-x86_64.dmg) | Same steps. Check About This Mac to identify your processor |
| Linux x86_64 | [DEB](https://github.com/KingCCawa/CopyDesk/releases/download/v0.5.4/CopyDesk-Linux-amd64.deb) · [tar.gz](https://github.com/KingCCawa/CopyDesk/releases/download/v0.5.4/CopyDesk-Linux-x86_64.tar.gz) | Open the DEB with the Debian / Ubuntu software installer, or extract the tar.gz and launch CopyDesk on a compatible desktop |

Check downloads against [SHA256SUMS.txt](https://github.com/KingCCawa/CopyDesk/releases/download/v0.5.4/SHA256SUMS.txt). Windows builds are unsigned. Mac builds are ad hoc signed without Apple notarization. Your OS may block first launch.

**Start with Simulation or public data.** Live execution has not been verified end to end with live accounts.

**Launching with start-gui.bat?** The EXE uses a separate profile. To update your source folder, review open orders and stops, close CopyDesk and extract the [Windows source update](https://github.com/KingCCawa/CopyDesk/releases/download/v0.5.4/CopyDesk-Windows-Source-Update.zip) to a separate folder. Drag your existing CopyDesk folder onto `update-copydesk.bat`. Requires Python 3.12. Clean Git checkouts on main use a fast-forward from GitHub. Other source folders get a backup of replaced files alongside the project. Your settings, credentials, logs and databases stay in place. Run `start-gui.bat` afterwards. Hover over the logo to check the version and path.

<details>
<summary><b>Upgrading from a source checkout or moving to another computer</b></summary>

Review open orders, positions and protective stops before interrupting monitoring. Disable auto-start in the old copy and exit all instances. A source checkout stores data in its project folder. Installed copies use the following locations.

| Platform | Profile folder |
| --- | --- |
| Windows | `%LOCALAPPDATA%\CopyDesk` |
| macOS | `~/Library/Application Support/CopyDesk` |
| Linux | `$XDG_DATA_HOME/copydesk`, defaulting to `~/.local/share/copydesk` |

1. Back up `.env`, `gui-config.json`, all `state*.db*` files including matching WAL and SHM files, and any logs you need. Treat all copies as private.
2. Before first launch, copy the backup into an empty profile folder. The app does not scan your machine for previous installations. Keep existing profiles separate to avoid mixing accounts.
3. Check the account, lead trader, mode, monitoring preferences and positions. Run only one copy per account. Source and installed versions have separate locks. Disable auto-start before uninstalling. Your profile remains on disk.

</details>

<a name="start"></a>

## Quick start

Click **EN** in the top bar to switch CopyDesk to English, or choose **运行配置 → 偏好设置 → 界面语言 → English**. Click **ZH** to switch back in the source build. Your choice is saved immediately. Some diagnostics and exchange messages may stay in their original language. Screenshots use offline examples.

Click the sun or moon in the title bar to switch between the [light](docs/adjust-light-en.png) and [dark](docs/binance-setup-en.png) themes. The logo switches with the theme. The [light icon](desktop/icon-light.svg) has a white background.

## Binance

### Try Binance with simulated funds

1. Select **Binance → Select Trader → Browse Traders**. Search by nickname, double-click a result, or paste a Binance Futures profile URL or numeric portfolio ID. Confirm the ID and click **Apply Trader**.
2. Choose **Simulation** and click **Monitor**. No API key is required. The first sync establishes a baseline. Monitoring alone does not start order execution.
3. Open **Copy P&L → Position Recon** to compare target, ledger and simulated positions. To change simulated capital, preview the result, stop monitoring, apply the change and sync again.
4. Check the [copy multiplier and order leverage](#sizing) in the side panel and review **Settings → Limits**. Save any changes and wait for a fresh sync. Click **Review & start** and confirm the mode, trader and amount before starting. Use the event log and pending orders to see what happened.

Public records can arrive late or have gaps. Entries must still be open and within the configured time window, which defaults to 240 seconds. A reconciliation difference alone does not trigger a trade.

| [Binance · Account setup](docs/binance-setup-en.png) | [Binance · Copy multiplier](docs/binance-multiplier-en.png) |
| :---: | :---: |
| <a href="docs/binance-setup-en.png"><img src="docs/binance-setup-en.png" width="100%" alt="Binance · Account setup"></a> | <a href="docs/binance-multiplier-en.png"><img src="docs/binance-multiplier-en.png" width="100%" alt="Binance · Copy multiplier"></a> |

<a name="binance-copy-multiplier"></a>
<a name="sizing"></a>

### Copy multiplier and order leverage

**Leave the copy multiplier at 1× to follow the trader in proportion to your capital.** Order leverage changes estimated initial margin. It does not multiply your target quantity.

| Copy multiplier · 0.1–10× in 0.1× steps | Order Leverage · whole numbers from 1× to 125× |
| :---: | :---: |
| [![Light theme with a 2× multiplier targeting 2,000 USDT](docs/adjust-copy-en.png)](docs/adjust-copy-en.png) | [![Dark theme with 20× leverage and a 1,000 USDT target at 1× copying](docs/adjust-leverage-en.png)](docs/adjust-leverage-en.png) |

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

[See the synced portfolio estimate](docs/binance-multiplier-en.png) · The side panel uses visible positions, including some that may be too old to copy. Here, 5× copying targets 450 USDT. At 2× leverage, estimated margin is 225 USDT, above the 100 USDT budget. The estimate for a 1% adverse move on each position excludes fees and funding and does not predict liquidation.

#### When a contract has a lower leverage cap

**Simulation** uses the selected leverage locally. **Testnet and Live** check the account’s tier for the contract and projected position value. Your own leverage limit under **Settings → Limits** still applies. A setting above that limit prevents copying from starting.

| Situation | What CopyDesk does |
| --- | --- |
| No position, 100× requested, 20× allowed | Recalculates margin at 20× for this symbol only. The global setting stays at 100×. |
| Existing position in the same direction | Keeps its current leverage if compatible. Incompatible positions, outstanding orders on the symbol or unverified tiers or settings block entry. |
| Insufficient margin | Reduces the order to fit, or skips it below the minimum quantity or notional. A market chase cannot exceed the original order’s leverage. |

In **Trade Events → Copy quality**, double-click a direct entry to see **Effective leverage** for a submitted order. Check **Event Log** for the reason an order was capped, reduced or skipped.

<a name="review-binance-entries-in-the-source-build"></a>

### Review Binance entries

[Copy quality (simulation)](docs/copy-quality-en.png) · [Chart (public data)](docs/market-chart-en.png)

In **Trade Events → Copy quality**, double-click a row to inspect the decision, order and available fill details. The app keeps up to 500 direct entry decisions in memory for the current account and trader. Closing the app clears these records. Synthetic top-ups and historical entries are excluded. A dash indicates missing confirmation. The price study counts sampled mark-price touches during each signal window. It cannot estimate fills or returns.

Double-click an open position or select **Chart & signals** to open public Binance candles. Select **View trade events** to filter the table by contract. The chart shows the trader’s public entries and exits. Use **Refresh chart** for new candles.

## OKX

### Browse OKX without a key

1. Select **OKX → Load Traders** and choose a trader. Alternatively, paste an OKX profile URL or a case-sensitive 16- or 18-character `uniqueCode` and click **Get Positions**.
2. Compare **Open Positions** and **Closed Positions**. The app shows up to 100 recent closes. Missing public fields show a dash. A contract count and a coin quantity use different units.
3. Enable 15-second refresh to hear alerts for new activity after the first snapshot. Switching back to Binance keeps the refresh running. Changing traders or opening a My account page stops public refresh.

<a name="okx-gallery"></a>

### OKX screenshots

Click a screenshot to enlarge it. All data is simulated. Press **F1** on any OKX page to see its example offline.

| [Open positions](docs/okx-positions-en.png) | [Closed positions](docs/okx-history-en.png) |
| :---: | :---: |
| [![Open positions](docs/okx-positions-en.png)](docs/okx-positions-en.png) | [![Closed positions](docs/okx-history-en.png)](docs/okx-history-en.png) |

| [Activity feed](docs/okx-activity-en.png) | [Account fills](docs/okx-fills-en.png) |
| :---: | :---: |
| [![Activity feed](docs/okx-activity-en.png)](docs/okx-activity-en.png) | [![Account fills](docs/okx-fills-en.png)](docs/okx-fills-en.png) |

| [Copy P&L](docs/okx-pnl-en.png) | [Copy settings](docs/okx-settings-en.png) |
| :---: | :---: |
| [![Copy P&L](docs/okx-pnl-en.png)](docs/okx-pnl-en.png) | [![Copy settings](docs/okx-settings-en.png)](docs/okx-settings-en.png) |

### Read OKX activity and account results

| Page | What it shows |
| --- | --- |
| Activity Feed | Public entries and exits with local times, direction, leverage and average price when disclosed. A missing position alone never triggers a close event. |
| [Copy P&L](docs/okx-pnl-en.png) | Active copy relationships. Filter by name or code to see totals for matching traders in one currency. Total, today’s and unrealized P&L are separate OKX fields. |
| Account Fills | Up to 100 perpetual executions from the last 3 days, including manual trades. Filter by contract. Local execution time uses OKX `fillTime`, down to milliseconds. Fees and realized P&L stay separate. No trader attribution is inferred. |

For either private page, click **Account Check**, select the environment and enter the matching OKX credentials with read access. Return to the page and click **Refresh account** or press **F5**. No trader code or copy activation is required. Optional 15-second refresh stops when you leave the page. After the first successful snapshot, new fills can trigger a sound. Clearing credentials or switching environments clears the reports.

## Account connections and risk controls

<details>
<summary><b>Binance · Testnet, live orders and position ownership</b></summary>

Stop monitoring before changing accounts. Under **Settings → Account**, select the target environment, enter its API key and secret, then click **Save & Connect**. CopyDesk stores verified Binance credentials locally in `.env`. Select the matching execution mode, save, and wait for both the account and lead trader to sync.

Check the allocation, leverage, per-symbol exposure, total exposure and stop limits. **An allocation of zero uses the full available calculation base. Live mode submits real orders.** Review the confirmation screen every time.

Stopping monitoring also stops local copying. Existing orders and positions can remain open. Review them at the exchange before changing traders or accounts. The close-all action can affect symbols held only manually. For mixed positions in the same direction, check the remaining quantity after closing.

**CopyDesk** checks account fills to distinguish managed positions from manual replacements. Missing IDs, unavailable fills or inconsistent history can block automated actions, including emergency exits. Inspect the exchange directly and retry reconciliation in Risk Center. For an uncertain order, keep the database and look up the original client order ID before taking further action.

Exchange stops are optional on Binance Testnet and Live. A pending request does not prove protection is active. A reduction can cancel the existing stop. Check and restore protection for the remaining position. Review partial exits and unresolved amounts in Risk Center. See [the testnet checklist](docs/TESTNET.md) and [the operations guide](docs/TERMINAL.md) for recovery scenarios in Chinese.

</details>

<details>
<summary><b>OKX · Start, edit or stop exchange-managed copying</b></summary>

Select **OKX → Copy Trading**, verify the trader and environment, and enter the matching key, secret and passphrase. Select **Check Copy Status**. Demo is the default. An unsupported demo request does not switch to live automatically.

[View the OKX settings screen](docs/okx-settings-en.png) or open **F1 → OKX settings** offline.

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

Build from the current checkout to include the controls shown here. To reproduce the v0.5.4 installers, use the [v0.5.4 source](https://github.com/KingCCawa/CopyDesk/tree/v0.5.4). Install `desktop/requirements.txt` and run `python desktop/build.py` on the target OS. Windows uses Inno Setup 6, macOS uses codesign and hdiutil, and Linux uses dpkg. Packages and checksums appear in `dist/installers/`.

[Operations guide (中文)](docs/TERMINAL.md) · [Maintenance](MAINTENANCE.md) · [Changelog](CHANGELOG.md) · [Third-party notices](THIRD-PARTY.md) · [MIT license](LICENSE)
