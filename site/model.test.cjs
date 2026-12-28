const test = require("node:test");
const assert = require("node:assert/strict");
const {portfolio, sizing} = require("./model.js");

const close = (a,b) => assert.ok(Math.abs(a-b)<1e-8, `${a} != ${b}`);

test("chart, realized ledger and fees reconcile across all examples", () => {
  for (const trader of [0,1,2]) for (const days of [7,30,90]) {
    const gross = portfolio(trader,days,1000,false);
    const net = portfolio(trader,days,1000,true);
    close(gross.pnl-net.pnl,net.totalFees);
    assert.equal(net.balances.length,days+1);
    assert.equal(net.trades.length,days);
    close(net.winRate, net.trades.filter(t=>t.pnl>0).length/days);
    for (const t of net.trades) {
      close(t.fee,(t.entry+t.exit)*t.quantity*.0005);
      close(t.pnl+t.fee,(t.side==="Long"?1:-1)*(t.exit-t.entry)*t.quantity);
      close(t.balance,net.balances[t.day]);
      close(t.balance-net.balances[t.day-1],t.pnl);
    }
    const dips = net.balances.map((v,i)=>1-v/Math.max(...net.balances.slice(0,i+1)));
    close(net.drawdown,Math.max(...dips));
    if(net.drawdown>0) close(net.drawdown,dips[net.trough]);
    else assert.equal(net.trough,null);
  }
});

test("changing the time window retains the same trades and starts with fresh funds", () => {
  const full = portfolio(2,90,5000,true);
  const week = portfolio(2,7,5000,true);
  assert.deepEqual(week.trades.map(t=>t.pnl),full.trades.slice(-7).map(t=>t.pnl));
  assert.equal(week.balances[0],5000);
});

test("a symbol cap changes the initial margin and preserves the target", () => {
  const capped = sizing(1000,200,10,20,5);
  const uncapped = sizing(1000,200,10,20,50);
  assert.equal(capped.target,uncapped.target);
  assert.deepEqual(capped,{target:20000,leverage:5,margin:4000,shortfall:3000});
  assert.equal(uncapped.margin,1000);
  assert.equal(uncapped.shortfall,0);
});
