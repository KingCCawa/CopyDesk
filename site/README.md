# CopyDesk website

[Open the live site](https://kingccawa.github.io/CopyDesk/)

Run `python site/build.py dist/site` from the repository root with a new or empty output folder. Open `dist/site/index.html` directly for a local preview. The four gallery options use native radio controls and CSS. The build inlines CSS and JavaScript. Localized images are separate cacheable files. The workspace starts in light mode and follows the theme switch, including zoom and full-size links. Social previews use the standard light theme. Star Sea previews belong in the GitHub Star section only. The preview.png alias keeps the original live poster. It needs no dependencies or account.

Run `python site/sample_poster.py` from the repository root with desktop dependencies and a Qt platform that has Chinese and Latin fonts to regenerate the watermarked live samples in Classic, Star Sea and Aurora. Run `python -m desktop.capture_okx` to refresh the OKX screenshots including the Star Sea desktop. Both generators use synthetic data. Check the three #star-studio previews and their full-size links in both languages.

GitHub Pages serves the root of the `gh-pages` branch. To update it, build into a fresh directory, review its contents, then commit those files including `.nojekyll` to that branch. Pushing to `main` alone does not publish the website. Download links target the named stable release. Update the version labels and URLs together at release time. Use ?lang=en or ?lang=zh to share a localized page.

The four notification samples use native radio controls with bilingual, fictional examples. They run entirely in the browser and do not submit any data. Test all four options at #notifications and check the setup link in both languages.

The three portfolios are fictional. Each simulated day has one round trip. Entry notional is 80%, 30% or 120% of the initial balance for Solstice, Harbor or Orbit respectively. The same quantity closes at the exit price. When enabled, the example fee is 0.05% of the actual notional of each fill. Changing the period takes the trailing 7, 30 or 90 days and resets the starting balance. The chart, drawdown calculation, ledger and CSV use the same trades. Drawdown uses realized daily balances including the starting balance. The calculator applies the example leverage cap to the margin estimate and keeps the target notional fixed. Nothing is sent to an exchange.

Run `node --test site/model.test.cjs` to verify the calculations without installing packages. For a visual check, switch languages and themes, view each screenshot, select a drawdown, export the CSV and test both the cap and insufficient margin examples on a narrow screen.
