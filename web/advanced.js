(function(root){
'use strict';
function liquidation(m){
 const o=m?.o;if(m?.e!=='forceOrder'||!o||!['BUY','SELL'].includes(o.S))return null;
 const qty=Number(o.z),price=Number(o.ap),time=Number(o.T),notional=qty*price;
 if(![qty,price,time,notional].every(Number.isFinite)||qty<=0||price<=0||time<=0||typeof o.s!=='string')return null;
 return {symbol:o.s,side:o.S==='SELL'?'long':'short',qty,price,time,notional};
}
function backtest(candles,{feePct=0.05,slippagePct=0.02}={}){
 if(!Array.isArray(candles)||candles.length<60||!Number.isFinite(feePct)||!Number.isFinite(slippagePct)||feePct<0||feePct>5||slippagePct<0||slippagePct>5)throw new Error('Нужно не менее 60 корректных свечей и допустимые расходы.');
 if(candles.some((c,i)=>![c.t,c.o,c.c].every(Number.isFinite)||c.o<=0||c.c<=0||(i>0&&c.t<=candles[i-1].t)))throw new Error('Некорректная история свечей.');
 const fast=root.Radar.ema(candles.map(c=>c.c),20),slow=root.Radar.ema(candles.map(c=>c.c),50),fee=feePct/100,slip=slippagePct/100;
 let balance=1000,pos=null,peak=1000,maxDrawdown=0;const trades=[],curve=[];
 function open(side,c){const p=c.o*(1+side*slip),qty=balance/(p*(1+fee));pos={side,price:p,qty,capital:balance,time:c.t};}
 function close(p,t){const exit=p*(1-pos.side*slip),pnl=pos.side*pos.qty*(exit-pos.price)-fee*pos.qty*(exit+pos.price);balance=Math.max(0,pos.capital+pnl);trades.push({side:pos.side>0?'LONG':'SHORT',entry:pos.price,exit,time:t,pnl});pos=null;}
 for(let i=50;i<candles.length;i++){
  const c=candles[i],j=i-1; // only information known before this candle opens
  const side=fast[j]>slow[j]?1:fast[j]<slow[j]?-1:0;
  if(pos&&side!==pos.side)close(c.o,c.t);
  if(!pos&&side&&balance>0)open(side,c);
  const mark=pos?Math.max(0,pos.capital+pos.side*pos.qty*(c.c-pos.price)-fee*pos.qty*(pos.price+c.c)):balance;
  peak=Math.max(peak,mark);maxDrawdown=Math.max(maxDrawdown,(peak-mark)/peak*100);
  curve.push({t:c.t,value:mark});
 }
 if(pos){const last=candles.at(-1);close(last.c,last.end||last.t);curve.at(-1).value=balance;peak=Math.max(peak,balance);maxDrawdown=Math.max(maxDrawdown,(peak-balance)/peak*100);}
 return {balance,returnPct:(balance/1000-1)*100,maxDrawdown,trades,curve,wins:trades.filter(t=>t.pnl>0).length,from:candles[50].t,to:candles.at(-1).end||candles.at(-1).t,feePct,slippagePct};
}
root.RadarAdvanced={liquidation,backtest};
if(typeof module!=='undefined')module.exports=root.RadarAdvanced;
})(typeof window!=='undefined'?window:globalThis);
