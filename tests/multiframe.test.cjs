'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {multiFrame}=require('../web/advisor.js');
const now=1700000123000,steps={'1h':3600000,'15m':900000,'5m':300000,'1d':86400000};
function bar(tf,side='up',overrides={}){
 const up=side==='up';
 return {direction:side,last:{end:Math.floor(now/steps[tf])*steps[tf]-1,c:up?101:99,o:100},r:50,vol:2,atr:2,support:99.5,resistance:100.5,...overrides};
}
function scenario(side='up'){
 return {now,updated:now-2000,price:side==='up'?101:99,frames:Object.fromEntries(Object.keys(steps).map(tf=>[tf,bar(tf,side)])),btc:bar('15m',side)};
}
test('aligned long and short only after confirmed closed breakout; illustrative target is 2R',()=>{
 for(const side of ['up','down']){
  const result=multiFrame(scenario(side));
  assert.equal(result.state,side==='up'?'long':'short');
  assert.equal(result.checks.every(x=>x.ok),true);
  const l=result.levels;
  assert.equal(Math.abs(l.target-l.reference),2*Math.abs(l.reference-l.stop));
  assert.ok(l.zoneMin<=l.reference&&l.reference<=l.zoneMax);
  assert.ok(side==='up'?l.stop<l.reference&&l.target>l.reference:l.stop>l.reference&&l.target<l.reference);
 }
});
test('conflict on any interval or BTC produces WAIT without levels',()=>{
 for(const tf of ['1h','15m','5m']){
  const x=scenario();x.frames[tf]=bar(tf,'down');
  assert.equal(multiFrame(x).state,'wait');assert.equal(multiFrame(x).levels,null);
 }
 const x=scenario();x.btc=bar('15m','down');assert.equal(multiFrame(x).state,'wait');
 x.isBtc=true;assert.equal(multiFrame(x).state,'long');
});
test('low volume, RSI extreme, failed candle breakout, retest failure or excessive distance: WAIT',()=>{
 for(const tweak of [
  x=>x.frames['5m'].vol=1.49,x=>x.frames['15m'].vol=.79,
  x=>x.frames['5m'].r=70,x=>x.frames['15m'].r=75,
  x=>x.frames['5m'].last.c=100.5,
  x=>x.frames['5m'].last.o=102,
  x=>x.price=100.5,x=>x.price=103,
 ]){
  const x=scenario();tweak(x);const result=multiFrame(x);assert.equal(result.state,'wait');assert.equal(result.levels,null);
 }
 const x=scenario('down');x.frames['5m'].r=30;assert.equal(multiFrame(x).state,'wait');
});
test('missing, stale, open or invalid bars, quote, context, blocked API fail closed',()=>{
 for(const tweak of [
  x=>delete x.frames['5m'],x=>delete x.btc,x=>x.price=null,x=>x.price=NaN,
  x=>x.updated=now-45001,x=>x.updated=now+5001,x=>x.blocked=true,
  x=>x.frames['1h'].last.end-=steps['1h'],x=>x.frames['5m'].last.end+=steps['5m'],
  x=>x.frames['15m'].atr=0,x=>x.frames['5m'].vol=NaN,
 ]){
  const x=scenario();tweak(x);const result=multiFrame(x);assert.equal(result.state,'wait');assert.equal(result.levels,null);
 }
});
test('high daily RSI and funding warn without claiming probability',()=>{
 const x=scenario();x.frames['1d'].r=78;x.funding=-.003;
 const result=multiFrame(x);assert.equal(result.state,'long');assert.equal(result.warnings.length,2);
});
