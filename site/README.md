# CopyDesk website

[Open the live site](https://kingccawa.github.io/CopyDesk/)

Run `python site/build.py dist/site` from the repository root with a new or empty output folder. Open `dist/site/index.html` directly for a local preview. The three gallery options use native radio controls and CSS. The build embeds all six localized gallery images, CSS and both scripts in the page and copies only public images. The preview.png alias and social previews use the sample live poster. It needs no dependencies or account.

Run `python site/sample_poster.py` from the repository root with desktop dependencies and a Qt platform that has Chinese and Latin fonts to regenerate the watermarked live samples in Classic, Starlight and Aurora. Run `python -m desktop.capture_okx` to refresh the OKX screenshots including the Starlight desktop. Both generators use synthetic data. Check the three #star-studio previews and their full-size links in both languages.

GitHub Pages serves the root of the `gh-pages` branch. To update it, build into a fresh directory, review its contents, then commit those files including `.nojekyll` to that branch. Pushing to `main` alone does not publish the website. The download links always target the latest GitHub release.

The four notification samples use native radio controls with bilingual, fictional examples. They run entirely in the browser and do not submit any data. Test all four options at #notifications and check the setup link in both languages.

The three portfolios are fictional. Each simulated day has one round trip. Entry notional is 80%, 30% or 120% of the initial balance for Solstice, Harbor or Orbit respectively. The same quantity closes at the exit price. When enabled, the example fee is 0.05% of the actual notional of each fill. Changing the period takes the trailing 7, 30 or 90 days and resets the starting balance. The chart, drawdown calculation, ledger and CSV use the same trades. Drawdown uses realized daily balances including the starting balance. The calculator applies the example leverage cap to the margin estimate and keeps the target notional fixed. Nothing is sent to an exchange.

Run `node --test site/model.test.cjs` to verify the calculations without installing packages. For a visual check, switch languages and themes, view each screenshot, select a drawdown, export the CSV and test both the cap and insufficient margin examples on a narrow screen.
