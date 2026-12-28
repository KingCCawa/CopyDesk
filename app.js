"use strict";
const $ = s => document.querySelector(s);
const all = s => [...document.querySelectorAll(s)];
const traders = [
  ["Solstice", "#f3c984", "M5 18L12 5l7 13zm5-3h4"],
  ["Harbor", "#7fd6bc", "M4 10q4-5 8 0t8 0M4 15q4-5 8 0t8 0"],
  ["Orbit", "#97baff", "M12 5a7 7 0 1 0 7 7M6 18 18 6m-5 0h5v5"]
];
let days = 30, active = [true,true,true], english = false, cursor = null;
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
    if (active[i] && active.filter(Boolean).length === 1) return;
    active[i] = !active[i];
    draw();
  };
  people.append(button);
});
// All periods use the tail of one fictional series. Two fills per day,
// each sized as a fixed fraction of the initial balance.
function series(i) {
  const funds = Number($("#funds").value);
  const fee = $("#cost").checked ? 2 * .0005 * [.8, .3, 1.2][i] : 0;
  const points = [funds];
  for(let d=91-days; d<=90; ++d) {
    const delta = [.0048,.0026,-.0005][i] + [.016,.009,.023][i] *
      (Math.sin(d*.83+i*2) + .9*Math.sin(2.4*d+2*i) + .52*Math.cos(d*.31+i));
    points.push(points.at(-1) + funds*(delta-fee));
  }
  return points;
}
function draw() {
  const w=plot.clientWidth, h=plot.clientHeight;
  const rows=traders.map((t,i)=>series(i)), show=rows.filter((r,i)=>active[i]).flat();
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
    const button=people.children[i], value=(row.at(-1)/row[0]-1)*100;
    button.setAttribute("aria-pressed",active[i]);
    button.querySelector("strong").textContent=(value>=0?"+":"")+value.toFixed(2)+"%";
    if(!active[i]) return;
    const color=traders[i][1];
    const path=row.map((v,d)=>[x(d),y(v)].join(",")).join(" L");
    svg+=`<path d="M${path}" fill="none" stroke="${color}" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"/>
      <circle cx="${x(days)}" cy="${y(row.at(-1))}" r="3.6" fill="${color}"/>`;
  });
  tip.hidden=cursor===null;
  if(!tip.hidden){
    const xx=x(cursor);
    svg+=`<path d="M${xx} 10V${h-26}" stroke="#fff8" stroke-dasharray="3 3"/>`;
    tip.textContent="D"+cursor+"  ·  USDT"+rows.map((r,i)=>active[i]?"\n"+traders[i][0]+"   "+fmt(r[cursor]):"").join("");
    tip.style.left=Math.max(0,xx>w/2?xx-tip.offsetWidth-10:xx+10)+"px";
  }
  chart.innerHTML=svg;
  all("[data-days]").forEach(b=>b.setAttribute("aria-pressed",+b.dataset.days===days));
}
function range(n){ days=n; cursor=null; draw(); }
all("[data-days]").forEach(b=>b.onclick=()=>range(+b.dataset.days));
$("#funds").onchange=$("#cost").onchange=draw;
$("#reset").onclick=()=>{ active.fill(true); $("#cost").checked=false; $("#funds").value="1000"; range(30); };
plot.onpointerdown=plot.onpointermove=e=>{
  cursor=Math.max(0,Math.min(days,Math.round(days*(e.clientX-plot.getBoundingClientRect().left)/(plot.clientWidth-65))));
  draw();
};
plot.onblur=plot.onpointerleave=()=>{cursor=null;draw();};
plot.onkeydown=e=>{
  if (e.key==="Escape") cursor=null;
  else if(["ArrowLeft","ArrowRight"].includes(e.key)) {
    e.preventDefault();
    cursor=Math.min(days,Math.max(0,(cursor??(e.key==="ArrowRight"?-1:days+1))+(e.key==="ArrowRight"?1:-1)));
  } else return;
  draw();
};
new ResizeObserver(draw).observe(plot);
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
language(!navigator.language.toLowerCase().startsWith("zh"));
