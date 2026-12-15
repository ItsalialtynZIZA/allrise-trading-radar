(function(root){
'use strict';
const intervals={'1m':60000,'5m':300000,'15m':900000,'1h':3600000,'4h':14400000,'1d':86400000};
function recent(at,now,maxAge=45000){return Number.isFinite(at)&&at<=now+5000&&now-at<=maxAge}
function validBar(b,frame,now){
 const step=intervals[frame];
 return !!step&&!!b&&[b.t,b.end,b.o,b.h,b.l,b.c,b.v].every(Number.isFinite)&&
 Number.isSafeInteger(b.t)&&b.t>=0&&b.t%step===0&&b.end===b.t+step-1&&b.t<=now+5000&&
 b.l>0&&b.l<=Math.min(b.o,b.c)&&b.h>=Math.max(b.o,b.c)&&b.v>=0;
}
function validBars(rows,frame,now,min=51){
 return Array.isArray(rows)&&rows.length>=min&&rows.length<=1500&&
 rows.every((x,i)=>validBar(x,frame,now)&&(i===0||x.t-rows[i-1].t===intervals[frame]))&&
 rows.at(-1).end>=now-90000;
}
function recentAnalysis(a,frame,now){
 const step=intervals[frame];
 return !!step&&!!a&&Number.isFinite(a.last?.end)&&a.last.end<now&&now-a.last.end<=step+90000
 &&['up','down','flat'].includes(a.direction);
}
function tickerRecent(t,now){
 return !!t&&recent(t.updatedAt,now)&&Number.isFinite(+t.lastPrice)&&+t.lastPrice>0&&
 Number.isFinite(+t.priceChangePercent)&&t.lastPrice!==null&&t.priceChangePercent!==null;
}
root.RadarFresh={intervals,recent,validBar,validBars,recentAnalysis,tickerRecent};
if(typeof module!=='undefined')module.exports=root.RadarFresh;
})(typeof window!=='undefined'?window:globalThis);
