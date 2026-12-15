const assert=require('node:assert/strict');const test=require('node:test');const F=require('../web/freshness.js');
const step=900000,now=step*1000+1000;
const rows=Array.from({length:52},(_,i)=>({t:step*(949+i),end:step*(950+i)-1,o:100,h:101,l:99,c:100,v:1}));
test('valid current contiguous candles',()=>assert.equal(F.validBars(rows,'15m',now),true));
test('reject stale or missing candle',()=>{assert.equal(F.validBars(rows.slice(0,-3),'15m',now),false);assert.equal(F.validBars(rows.filter((_,i)=>i!==25),'15m',now),false)});
test('reject malformed or future data',()=>{assert.equal(F.validBar({...rows[0],h:80},'15m',now),false);assert.equal(F.validBar({...rows[0],c:NaN},'15m',now),false);assert.equal(F.recent(now+999999,now),false)});
test('ticker expires on exchange timestamp',()=>{const t={lastPrice:'100',priceChangePercent:'1',updatedAt:now-100};assert.equal(F.tickerRecent(t,now),true);assert.equal(F.tickerRecent(t,now+46000),false)});
test('analysis expires at frame boundary',()=>{const a={last:{end:now-step},direction:'up'};assert.equal(F.recentAnalysis(a,'15m',now),true);assert.equal(F.recentAnalysis(a,'15m',now+100000),false)});
