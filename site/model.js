/* Deterministic examples. No market, account, or network inputs. */
"use strict";
const DemoModel = (() => {
  function portfolio(index, days, initial, withFees) {
    const balances = [initial], trades = [];
    let peak = initial, drawdown = 0, trough = null, wins = 0, totalFees = 0;
    const amount = initial * [.8, .3, 1.2][index];
    const base = [64000, 3100, 148][index];
    const symbol = ["BTCUSDT", "ETHUSDT", "SOLUSDT"][index];
    for (let d = 91 - days; d <= 90; ++d) {
      const day = d - 90 + days;
      const delta = [.0048, .0026, -.0005][index] + [.016, .009, .023][index] *
        (Math.sin(d*.83+index*2) + .9*Math.sin(2.4*d+2*index) + .52*Math.cos(d*.31+index));
      const sign = (d + index) % 3 ? 1 : -1;
      const entry = base * (1 + .045*Math.sin(d*.4 + index));
      const quantity = amount / entry;
      const exit = entry + sign * initial * delta / quantity;
      const fee = withFees ? (entry + exit) * quantity * .0005 : 0;
      const pnl = sign * (exit - entry) * quantity - fee;
      const balance = balances[balances.length-1] + pnl;
      peak = Math.max(peak, balance);
      const decline = (peak - balance) / peak;
      if (decline > drawdown) {
        drawdown = decline;
        trough = day;
      }
      totalFees += fee;
      if (pnl > 0) ++wins;
      balances.push(balance);
      trades.push({day, symbol, side:sign === 1 ? "Long" : "Short", entry, exit, quantity, fee, pnl, balance});
    }
    return {balances, trades, drawdown, trough, winRate:wins/days, totalFees, pnl:balances[balances.length-1]-initial};
  }

  function sizing(balance, share, multiplier, requested, limit) {
    const leverage = Math.min(requested, limit);
    const target = balance * share / 100 * multiplier;
    const margin = target / leverage;
    return {target, leverage, margin, shortfall:Math.max(0, margin - balance)};
  }
  return {portfolio, sizing};
})();
if (typeof module !== "undefined") module.exports = DemoModel;
