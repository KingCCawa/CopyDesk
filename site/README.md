# CopyDesk website

[Open the live site](https://kingccawa.github.io/CopyDesk/)

Run `python site/build.py dist/site` from the repository root with a new or empty output folder. Open `dist/site/index.html` directly for a local preview. The build copies only the site, product icon and twelve localized screenshots. It needs no dependencies or account.

GitHub Pages serves the root of the `gh-pages` branch. To update it, build into a fresh directory, review its contents, then commit those files including `.nojekyll` to that branch. Pushing to `main` alone does not publish the website. The download links always target the latest GitHub release.

The three portfolios are fictional. Each simulated day has one round trip. Entry notional is 80%, 30% or 120% of the initial balance for Solstice, Harbor or Orbit respectively. The same quantity closes at the exit price. When enabled, the example fee is 0.05% of the actual notional of each fill. Changing the period takes the trailing 7, 30 or 90 days and resets the starting balance. The chart, drawdown calculation, ledger and CSV use the same trades. Drawdown uses realized daily balances including the starting balance. The calculator applies the example leverage cap to the margin estimate and keeps the target notional fixed. Nothing is sent to an exchange.

Run `node --test site/model.test.cjs` to verify the calculations without installing packages. For a visual check, switch languages and themes, view each screenshot, select a drawdown, export the CSV and test both the cap and insufficient margin examples on a narrow screen.
