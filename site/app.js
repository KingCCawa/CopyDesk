"use strict";
const $ = s => document.querySelector(s);
const all = s => [...document.querySelectorAll(s)];
const traders = [
  ["Solstice", "#f3c984", "M5 18L12 5l7 13zm5-3h4"],
  ["Harbor", "#7fd6bc", "M4 10q4-5 8 0t8 0M4 15q4-5 8 0t8 0"],
  ["Orbit", "#97baff", "M12 5a7 7 0 1 0 7 7M6 18 18 6m-5 0h5v5"]
];
let days = 30, compareAll = true, english = false, cursor = null;
const fmt = n => n.toLocaleString("en-US",{maximumFractionDigits:2,minimumFractionDigits:2});
const people = $("#traders"), plot = $("#plot"), tip = $("#tip");
traders.forEach(([name,color,path],i) => {
  const button = document.createElement("button");
  button.className = "trader";
  button.style.setProperty("--tint",color);
  button.innerHTML = `<svg width="32" height="32" viewBox="0 0 24 24" aria-hidden="true">
  <circle cx="12" cy="12" r="12" fill="${color}" fill-opacity=".12"/>
  <path d="${path}" stroke="${color}" stroke-linecap="round" stroke-linejoin="round" fill="none" stroke-width="1.6"/></svg>${name}<strong></strong>`;
  button.onclick = () => {
    $("#inspect").value=String(i);
    compareAll=false;
    selectTrader();
  };
  people.append(button);
});
let page=0, pinned=null, portfolios;
const pageSize=4;
const selected=()=>portfolios[+$("#inspect").value];
function refresh(){
  portfolios=traders.map((_,i)=>DemoModel.portfolio(i,days,+$("#funds").value,$("#cost").checked));
  selectTrader();
}
function selectTrader(){
  $("#compare").setAttribute("aria-pressed",compareAll);
  page=0;
  pinned=cursor=null;
  review();
  draw();
}
function draw() {
  const w=plot.clientWidth, h=plot.clientHeight;
  const current=Number($("#inspect").value);
  const active=traders.map((_,i)=>compareAll||i===current);
  const rows=portfolios.map(p=>p.balances), show=rows.filter((r,i)=>active[i]).flat();
  const low=Math.min(...show), high=Math.max(...show), dy=(high-low)*1.16;
  const x=d=>d*(w-65)/days, y=v=>18+(high+(high-low)*.08-v)/dy*(h-48);
  const chart=$("#chart");
  chart.setAttribute("viewBox",[0,0,w,h].join(" "));
  let svg="";
  for (let k=0;k<5;k++) {
    const v=high+(high-low)*.08-k*dy/4, a=y(v);
    svg += `<path d="M0 ${a}H${w-65}" stroke="#ffffff18" stroke-dasharray="3 4"/>
      <text x="${w}" y="${a+4}" text-anchor="end" fill="#adb1bb" font-size="11">${Math.round(v).toLocaleString('en-US')}</text>`;
  }
  for(let k=0;k<=4;k++){
    const d=Math.round(days*k/4);
    svg+=`<text x="${x(d)}" y="${h-8}" text-anchor="${k?'middle':'start'}" fill="#adb1bb" font-size="11">D${d}</text>`;
  }
  rows.forEach((row,i)=>{
    const button=people.children[i], value=(row[row.length-1]/row[0]-1)*100;
    button.setAttribute("aria-pressed",i===current);
    button.querySelector("strong").textContent=(value>=0?"+":"")+value.toFixed(2)+"%";
    if(!active[i]) return;
    const color=traders[i][1];
    const path=row.map((v,d)=>[x(d),y(v)].join(",")).join(" L");
    svg+=`<path d="M${path}" fill="none" stroke="${color}" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"/>
      <circle cx="${x(days)}" cy="${y(row[row.length-1])}" r="3.6" fill="${color}"/>`;
  });
  const day=cursor??pinned;
  tip.hidden=day===null;
  if(!tip.hidden){
    const xx=x(day);
    svg+=`<path d="M${xx} 10V${h-26}" stroke="#fff8" stroke-dasharray="3 3"/>`;
    tip.textContent="D"+day+"  ·  USDT"+rows.map((r,i)=>active[i]?"\n"+traders[i][0]+"   "+fmt(r[day]):"").join("");
    tip.style.left=Math.max(0,xx>w/2?xx-tip.offsetWidth-10:xx+10)+"px";
  }
  chart.innerHTML=svg;
  all("[data-days]").forEach(b=>b.setAttribute("aria-pressed",+b.dataset.days===days));
}
function range(n){ days=n; refresh(); }
all("[data-days]").forEach(b=>b.onclick=()=>range(+b.dataset.days));
$("#funds").onchange=$("#cost").onchange=refresh;
$("#reset").onclick=()=>{ compareAll=true; $("#inspect").value="0"; $("#cost").checked=false; $("#funds").value="1000"; range(30); };
plot.onpointerdown=plot.onpointermove=e=>{
  cursor=Math.max(0,Math.min(days,Math.round(days*(e.clientX-plot.getBoundingClientRect().left)/(plot.clientWidth-65))));
  draw();
};
plot.onblur=plot.onpointerleave=()=>{cursor=null;draw();};
plot.onkeydown=e=>{
  if (e.key==="Escape") {cursor=pinned=null; review();}
  else if(["ArrowLeft","ArrowRight"].includes(e.key)) {
    e.preventDefault();
    cursor=Math.min(days,Math.max(0,(cursor??pinned??(e.key==="ArrowRight"?-1:days+1))+(e.key==="ArrowRight"?1:-1)));
  } else return;
  draw();
};
if(window.ResizeObserver) new ResizeObserver(draw).observe(plot);
else window.addEventListener("resize",draw);
function review(){
  const {trades,pnl,winRate,drawdown,totalFees,trough}=selected();
  $("#profit").textContent=(pnl>0?"+":"")+fmt(pnl);
  $("#profit").className=pnl<0?"down":"up";
  $("#drawdown").textContent=fmt(100*drawdown)+"%";
  $("#wins").textContent=fmt(100*winRate)+"%";
  $("#fees").textContent=fmt(totalFees);
  $("#worst").disabled=trough===null;
  const summary=$("#selection");
  summary.hidden=pinned===null;
  if(!summary.hidden){
    const label=pinned===trough?(english?"Max drawdown":"最大回撤低点"):(english?"Balance":"余额");
    summary.textContent=`${label} · D${pinned} · ${fmt(selected().balances[pinned])} USDT`;
  }
  $("#prev").disabled=page===0;
  $("#next").disabled=(page+1)*pageSize>=days;
  $("#page").textContent=(page+1)+" / "+Math.ceil(days/pageSize);
  const end=days-page*pageSize;
  $("#transactions").innerHTML=trades.slice(Math.max(0,end-pageSize),end).reverse().map(t=>{
    const side=english?t.side:(t.side==="Long"?"多":"空");
    return `<tr class="${pinned===t.day?"selected":""}">
      <td><button data-day="${t.day}">D${t.day}</button></td><td>${t.symbol}</td>
      <td class="${t.side==="Long"?"up":"down"}">${side}</td>
      <td>${fmt(t.entry)}</td><td>${fmt(t.exit)}</td><td>${fmt(t.fee)}</td>
      <td class="${t.pnl<0?"down":"up"}">${fmt(t.pnl)}</td><td>${fmt(t.balance)}</td></tr>`;
  }).join("");
}
function locate(day){
  pinned=day;
  cursor=null;
  if(day) page=Math.floor((days-day)/pageSize);
  review();
  draw();
}
$("#transactions").onclick=e=>{
  const row=e.target.closest("tr");
  if(!row) return;
  const day=+row.querySelector("button").dataset.day;
  locate(day===pinned?null:day);
  if(!e.detail) $('[data-day="'+day+'"]').focus({preventScroll:true});
};
$("#inspect").onchange=()=>{compareAll=false;selectTrader();};
$("#compare").onclick=()=>{compareAll=!compareAll;selectTrader();};
$("#worst").onclick=()=>locate(selected().trough);
$("#prev").onclick=()=>{--page;locate(null);};
$("#next").onclick=()=>{++page;locate(null);};
plot.onclick=()=>{if(cursor!==null) locate(cursor===pinned?null:cursor);};
$("#csv").onclick=()=>{
  const name=traders[+$("#inspect").value][0];
  const header=english?"Day,Symbol,Side,Entry,Exit,Quantity,Fees,Net P&L,Balance":"日期,合约,方向,开仓价,平仓价,数量,手续费,净盈亏,余额";
  const lines=selected().trades.map(t=>[
    t.day,t.symbol,english?t.side:(t.side==="Long"?"多":"空"),
    ...[t.entry,t.exit,t.quantity,t.fee,t.pnl,t.balance].map(n=>n.toFixed(10))
  ].join(","));
  const link=document.createElement("a");
  link.href=URL.createObjectURL(new Blob(["\uFEFF",[header,...lines].join("\r\n")],{type:"text/csv;charset=utf-8"}));
  link.download=`CopyDesk-demo-${name}-${days}D.csv`;
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),30000);
};

let screenName="live";
const captions={
  live:["实盘跟单分享图 · 源码版","Live copy poster · Source build"],
  gaps:["查看哪些入场信号没有成交","Review entries that did not fill"],
  okx:["核对 OKX 持仓与保证金","Check OKX positions and margin"]
};
function showScreen(){
  const note=captions[screenName][+english];
  const url=screenName+(english?"-en":"")+".png";
  $("#original").href=url;
  $("#product").src=url;
  $("#product").alt="CopyDesk · "+note;
  if($("#zoom").open) updateZoom();
  $("#screenNote").textContent=(english?"Sample data · ":"示例数据 · ")+note;
  all("[data-screen]").forEach(b=>b.setAttribute("aria-pressed",b.dataset.screen===screenName));
}
const tabs=all("[data-screen]");
for (const [i,button] of tabs.entries()){
  button.onclick=()=>{screenName=button.dataset.screen;showScreen();};
  button.onkeydown=e=>{
    if(!["ArrowLeft","ArrowRight"].includes(e.key)) return;
    e.preventDefault();
    const next=tabs[(i+(e.key==="ArrowRight"?1:-1)+tabs.length)%tabs.length];
    next.focus();
    next.click();
  };
}
$("#product").onerror=()=>{
  $("#screenNote").textContent=english?"Image unavailable. Open the full image below.":"加载失败，请点下方原图链接。";
};
function updateZoom(){
  $("#zoom img").src=$("#product").src;
  $("#zoom img").alt=$("#product").alt;
  $("#zoom").scrollTo(0,0);
}
function moveZoom(step){
  const index=tabs.findIndex(tab=>tab.dataset.screen===screenName);
  tabs[(index+step+tabs.length)%tabs.length].click();
}
$("#backScreen").onclick=()=>moveZoom(-1);
$("#nextScreen").onclick=()=>moveZoom(1);
$("#zoom").onkeydown=e=>{
  if(e.key!=="ArrowRight" && e.key!=="ArrowLeft") return;
  e.preventDefault();
  moveZoom(e.key==="ArrowRight"?1:-1);
};
$("#expand").onclick=()=>{
  updateZoom();
  if($("#zoom").showModal) $("#zoom").showModal();
  else $("#original").click();
};
$("#dismiss").onclick=()=>$("#zoom").close();
$("#zoom").onclick=e=>{if(e.target===$("#zoom")) $("#zoom").close();};
function calculate(){
  const balance=$("#balance").valueAsNumber;
  const mult=+$("#mult").value, lev=+$("#lev").value;
  $("#multVal").textContent=mult.toFixed(1)+"×";
  $("#levVal").textContent=lev+"×";
  if(!Number.isFinite(balance) || !$("#balance").validity.valid){
    for(const id of ["#target","#margin","#applied"]) $(id).textContent="—";
    $("#used").style.width="0";
    $("#calcnote").classList.add("warn");
    $("#calcnote").textContent=english?"Enter 1 to 1,000,000,000 USDT.":"请输入 1 至 1,000,000,000 USDT。";
    return;
  }
  const {target,leverage,margin,shortfall}=DemoModel.sizing(balance,parseFloat($("#weight").value),mult,lev,parseInt($("#cap").value,10));
  $("#target").textContent=fmt(target);
  $("#margin").textContent=fmt(margin)+" USDT";
  $("#applied").textContent=leverage+"×";
  $("#used").style.width=Math.min(100,margin/balance*100)+"%";
  const note=[];
  $("#calcnote").classList.toggle("warn",shortfall>0);
  if(lev>leverage) note.push(english?`Capped at ${leverage}× for this example. `:`按示例上限 ${leverage}× 试算。`);
  if(shortfall>0) note.push(english?`Margin exceeds balance by ${fmt(shortfall)} USDT.`:`保证金比本金多 ${fmt(shortfall)} USDT，无法覆盖。`);
  else note.push(english?`Margin uses ${fmt(margin/balance*100)}% of your balance.`:`预计占用本金的 ${fmt(margin/balance*100)}%。`);
  $("#calcnote").textContent=note.join("");
}
$(".inputs").oninput=calculate;
$("#calcReset").onclick=()=>{
  all(".inputs input").forEach(el=>el.value=el.defaultValue);
  all(".inputs select").forEach(el=>el.selectedIndex=[...el.options].findIndex(o=>o.defaultSelected));
  calculate();
};
function localizeControls(){
  for(const [id,zh,en] of [
    ["backScreen","上一张","Previous image"],["nextScreen","下一张","Next image"],
    ["expand","放大预览","Expand preview"],["dismiss","关闭","Close"],
    ["inspect","选择复盘对象","Review trader"],["plot","余额对比","Balance comparison"],
    ["prev","上一页","Previous page"],["next","下一页","Next page"]
  ]) $("#"+id).setAttribute("aria-label",english?en:zh);
}
function language(en){
  english=en;
  document.documentElement.lang=en?"en":"zh-CN";
  document.title=en?"CopyDesk · Binance and OKX desktop copy trading":"CopyDesk · 币安与 OKX 桌面跟单工作台";
  all("[data-en]").forEach(el=>{
    el.dataset.zh ??= el.innerHTML;
    if(en) el.textContent=el.dataset.en;
    else el.innerHTML=el.dataset.zh;
  });
  $("#language").textContent=en?"中文":"EN";
  $("#language").setAttribute("aria-label",en?"中文":"English");
  $("#theme").setAttribute("aria-label",en?"Toggle theme":"切换主题");
  all(".guide").forEach(a=>a.href=a.href.replace(/GUIDE(?:\.zh-CN)?\.md/,en?"GUIDE.md":"GUIDE.zh-CN.md"));
  all("#features img").forEach(img=>img.src=img.getAttribute("src").replace(/(-en)?\.png$/,en?"-en.png":".png"));
  localizeControls();
  showScreen();
  calculate();
  review();
  draw();
}
$("#language").onclick=()=>language(!english);
$("#theme").onclick=()=>document.documentElement.classList.toggle("dark");
$("#share").onclick=async()=>{
  const url=location.protocol==="file:"?"https://github.com/KingCCawa/CopyDesk":location.href.split("#")[0];
  try{
    await navigator.clipboard.writeText(url);
    $("#share").textContent=english?"Copied":"已复制";
    setTimeout(()=>$("#share").textContent=english?"Copy link":"复制链接",1600);
  } catch { window.prompt(english?"Copy link":"复制链接",url); }
};
const os=/Win/.test(navigator.platform)?"Windows":/Mac/.test(navigator.platform)?"macOS":/Linux.*(x86_64|amd64)/.test(navigator.platform)?"Linux":null;
if(os) $('[data-os="'+os+'"]').classList.add("current");
refresh();
language(!navigator.language.toLowerCase().startsWith("zh"));
