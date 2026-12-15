'use strict';
(function(){
const el=id=>document.getElementById(id);
const make=(tag,text,cls)=>{const x=document.createElement(tag);if(text!==undefined)x.textContent=text;if(cls)x.className=cls;return x};
const higherTF={'1m':'15m','5m':'15m','15m':'1h','1h':'4h','4h':'1d','1d':null};
const intervalMs={'1m':60000,'5m':300000,'15m':900000,'1h':3600000,'4h':14400000,'1d':86400000};
const isRecent=(a,t)=>RadarFresh.recentAnalysis(a,t,Date.now());
let tab='overview',digest='',lastPlan=null,lastRiskDigest='',lastSymbol='',scanBusy=false,scanAt=0,scanData=[];
let eventList=safeLoad('radar-events',[]).filter(x=>x&&typeof x.key==='string'&&typeof x.symbol==='string'&&typeof x.side==='string'&&Number.isFinite(x.at)).slice(0,30);
function renderEvents(){
 const box=el('eventRows');box.replaceChildren();
 if(!eventList.length){box.append(make('p','Пока нет наблюдений с подтверждённым пробоем.','note'));return}
 for(const v of eventList){
  const row=make('div',undefined,'event-row'),head=make('div'),b=make('b',v.symbol+' · '+(modes[v.tf]||v.tf)+' · '+(v.side==='up'?'Пробой вверх':'Пробой вниз'),v.side==='up'?'up':'down');
  head.append(b,make('div','Закрытие '+price(v.close)+' · уровень '+price(v.level)+' USDT','note'));
  row.append(head,make('span',new Intl.DateTimeFormat('ru-RU',{timeZone:'Asia/Almaty',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}).format(v.at)+' UTC+5'));box.append(row);
 }
}
function recordEvent(a,plan){
 if(!plan.event)return;
 const key=[symbol,tf,a.last.end,plan.event].join(':');
 if(eventList.some(x=>x.key===key))return;
 eventList.unshift({key,symbol,tf,side:plan.event,at:a.last.end,close:a.last.c,level:plan.event==='up'?a.resistance:a.support});eventList=eventList.slice(0,30);save('radar-events',eventList);renderEvents()
}
function card(p){
 const c=make('div',undefined,'advice-card'),h=make('div',undefined,'advice-card-head');
 h.append(make('b',p.side==='up'?'LONG':'SHORT',p.side==='up'?'green':'red'),make('span',p.passed+'/'+p.tests.length,'mono'));
 const m=make('div',undefined,'meter'+(p.side==='down'?' down':'')),fill=make('div');fill.style.width=(100*p.passed/p.tests.length)+'%';m.append(fill);
 c.append(h,m,make('small','Уровень наблюдения'),make('strong',price(p.level)+' USDT',p.side==='up'?'green':'red'),make('small',p.broken?(p.volumeConfirmed?'Закрытие за уровнем, объём подтверждает':'Закрытие за уровнем, объём слабый'):'Закрытие за уровнем пока не зафиксировано'));
 return c;
}
function criterionDetail(t){
 if(t.name==='Закрытие за уровнем')return price(t.detail)+' USDT';
 if(t.name==='Свеча и повышенный объём')return t.detail.replace('.',',');
 if(t.detail==='up'||t.detail==='down'||t.detail==='flat')return dirName(t.detail);
 return String(t.detail)
}
function renderPlan(p,higher){
 const content=el('advisorContent');content.replaceChildren();
 if(!p.ready){content.append(make('p',p.reason,'muted'));return}
 if(tab==='overview'){
   const g=make('div',undefined,'advice-grid');g.append(card(p.long),card(p.short));content.append(g,make('p','Число выполненных условий, не вероятность прибыли. Старший интервал: '+(higher?modes[higher]:'не выбран')+'.','note'));
   content.append(make('p','Проверь стоп, допустимый убыток и комиссию до любого решения. Не входи только из-за цвета сигнала.','note'));return
 }
 const v=tab==='long'?p.long:p.short,up=v.side==='up';
 content.append(card(v));const test=make('div',undefined,'criteria');
 for(const t of v.tests){
  const row=make('div',undefined,'criterion'),status=t.ok===true?'✓ Да':t.ok===false?'· Нет':'— Нет данных';
  row.append(make('span',t.name+' · '+criterionDetail(t)),make('b',status,t.ok===true?'green':t.ok===false?'gold':'muted'));test.append(row)
 }
 content.append(test,make('p',up?'Условие наблюдения: закрытие свечи выше сопротивления с повышенным объёмом. Возврат под уровень ослабляет сценарий.':'Условие наблюдения: закрытие свечи ниже поддержки с повышенным объёмом. Возврат выше уровня ослабляет сценарий.','note'));
}
let multiDigest='';
function renderMultiFrame(){
 const context=RadarAdvisor.multiFrame({frames:Object.fromEntries(TF.map((t,i)=>[t,advisorFrames[i]])),btc:btcAnalysis,isBtc:symbol==='BTCUSDT',price:currentTicker(symbol)?+currentTicker(symbol).lastPrice:null,updated:advisorUpdated,now:Date.now(),funding:advisorFunding,blocked:apiRestricted});
 const key=JSON.stringify([symbol,context]);
 if(multiDigest===key)return;multiDigest=key;
 const title=el('entryVerdict');
 title.textContent=context.state==='wait'?'WAIT · ждать подтверждения':context.state==='long'?'LONG · сценарий роста':'SHORT · сценарий снижения';
 title.className=context.state==='wait'?'gold':context.state==='long'?'up':'down';
 set('entryPair',symbol+' · 1ч / 15м / 5м');
 set('entryUpdated',context.at?'Данные '+time(context.at)+' UTC+5':'Нет свежих данных');
 const rows=el('entryFrames');rows.replaceChildren();
 for(const r of context.rows){
  const cell=make('div',undefined,'entry-frame');
  cell.append(make('small',modes[r.tf]),make('b',r.direction?dirName(r.direction):'Нет данных',r.direction?trendClass(r.direction):'muted'),make('small',r.r===null?'—':'RSI '+fmt(r.r,1)+' · '+fmt(r.vol,2)+'×'));rows.append(cell);
 }
 const checks=el('entryChecks');checks.replaceChildren();
 const sorted=[...context.checks].sort((a,b)=>Number(a.ok)-Number(b.ok));
 for(const c of sorted){
  const row=make('div',undefined,'entry-check');
  row.append(make('span',c.ok?'✓':'!',c.ok?'up':'gold'),make('span',c.label+' · '+c.detail));checks.append(row);
 }
 const warning=el('entryWarnings');warning.replaceChildren();
 for(const w of context.warnings)warning.append(make('div',w,'caution'));
 const l=context.levels,levels=el('entryLevels');levels.hidden=!l;
 if(l){
  set('entryZone',price(l.zoneMin)+' – '+price(l.zoneMax));set('entryReference',price(l.reference));
  set('entryStop',price(l.stop));set('entryTarget',price(l.target));set('entryRisk',fmt(l.riskPct,2)+'%');
 }
}
function update(force=false){
 renderMultiFrame();
 if(symbol!==lastSymbol){set('advisorMessage','');lastSymbol=symbol}updateScanPrices();
 const htf=higherTF[tf],higherRaw=htf?advisorFrames[TF.indexOf(htf)]:null,contextFresh=Date.now()-advisorUpdated<60000;
 const a=selectedAnalysis,higher=contextFresh&&isRecent(higherRaw,htf)?higherRaw:null,btc=contextFresh&&isRecent(btcAnalysis,'15m')?btcAnalysis:null;
 const fresh=!!freshness()&&isRecent(a,tf);
 const p=RadarAdvisor.evaluate({a,higher,btc,isBtc:symbol==='BTCUSDT',fresh,funding:contextFresh?advisorFunding:null});
 const key=JSON.stringify([symbol,tf,tab,p,a?.last?.end,htf]);
 if(!force&&key===digest){updateRisk();return}
 digest=key;lastPlan=p;set('advisorPair',symbol+' · '+modes[tf]);set('advisorTime',p.ready?'Свеча '+time(a.last.end)+' UTC+5':'Ожидание данных');
 set('advisorTitle',p.ready?p.title:'Ждать свежих данных',p.ready?p.klass:'gold');
 set('advisorNarrative',p.ready?p.description:p.reason);
 const warn=el('advisorWarnings');warn.replaceChildren();
 if(p.ready){for(const w of p.warnings)warn.append(make('div',w,'caution'));if(!p.warnings.length)warn.append(make('div','Явных конфликтов по проверенным правилам не выявлено. Рыночный риск остаётся.','note'));recordEvent(a,p)}
 el('alertLong').disabled=!p.ready;el('alertShort').disabled=!p.ready;
 renderPlan(p,htf);updateRisk();
}
function addLevel(which){
 if(!lastPlan?.ready||!freshness())return;
 const p=lastPlan[which],d=which==='long'?'above':'below';
 if(alerts.some(a=>a.symbol===symbol&&a.dir===d&&a.price===p.level&&!a.hit)){set('advisorMessage','Такое оповещение уже активно.');return}
 alerts.push({symbol,price:p.level,dir:d,hit:false});save('radar-alerts',alerts);renderAlerts();checkAlerts();set('advisorMessage','Оповещение добавлено: '+symbol+' · '+price(p.level)+' USDT. Работает при открытой панели.');
}
el('advisor').querySelector('.advisor-tabs').addEventListener('click',e=>{if(!e.target.dataset.advice)return;tab=e.target.dataset.advice;el('advisor').querySelectorAll('[data-advice]').forEach(b=>{b.classList.toggle('active',b.dataset.advice===tab);b.setAttribute('aria-pressed',String(b.dataset.advice===tab))});update(true)});
el('alertLong').onclick=()=>addLevel('long');el('alertShort').onclick=()=>addLevel('short');
el('clearEvents').onclick=()=>{eventList=[];save('radar-events',eventList);renderEvents()};
function updateRisk(){
 const n=id=>el(id).value.trim()===''?NaN:Number(el(id).value);
 const inp={capital:n('riskCapital'),riskPct:n('riskPct'),entry:n('riskEntry'),stop:n('riskStop'),target:n('riskTarget'),side:el('riskSide').value,feePct:n('riskFee')};
 const market=stats[symbol],canUse=RadarFresh.tickerRecent(market,Date.now());el('usePrice').disabled=!canUse;
 const nearCurrent=canUse&&Number.isFinite(inp.entry)&&Math.abs(inp.entry-(+market.lastPrice))/(+market.lastPrice)<0.1;
 const k=JSON.stringify([inp,selectedAnalysis?.atrPct,symbol,tf,!!freshness(),nearCurrent]);
 if(k===lastRiskDigest)return;lastRiskDigest=k;
 const r=RadarAdvisor.risk(inp);
 for(const i of ['riskBudget','riskNotional','riskQuantity','riskGain','riskRR','riskDistance'])set(i,'—','');
 if(!r.ok){set('riskMessage',Object.values(inp).some(x=>typeof x==='number'&&!Number.isFinite(x))?'Заполни капитал, вход, стоп и цель.':r.error,'gold');return}
 set('riskBudget',fmt(r.budget,4)+' USDT','gold');set('riskNotional',fmt(r.notional,3)+' USDT');set('riskQuantity',fmt(r.quantity,8));set('riskGain',fmt(r.gain,3)+' USDT',r.gain>0?'up':'down');set('riskRR',fmt(r.rr,2)+' : 1',r.rr>=2?'up':'gold');set('riskDistance',fmt(r.stopPct,3)+'%');
 const notes=['При исполнении ровно по стопу расчётный убыток с комиссией ≈ '+fmt(r.budget,4)+' USDT.'];
 if(r.notional>inp.capital)notes.push('Номинал выше капитала; это потребует маржи с плечом. Калькулятор не рекомендует плечо.');
 if(inp.riskPct>2)notes.push('Риск более 2% капитала на одну сделку заметно увеличивает возможную просадку.');
 if(r.rr<=0)notes.push('По заданной цели оценочная прибыль не покрывает комиссии.');
 else if(r.rr<1)notes.push('Потенциал на цели меньше планируемого риска.');
 if(nearCurrent&&isRecent(selectedAnalysis,tf)&&freshness()&&r.stopPct<selectedAnalysis.atrPct)notes.push('Дистанция стопа в процентах меньше ATR выбранного интервала; обычные колебания могут задевать стоп.');
 set('riskMessage',notes.join(' '),notes.length>1?'gold':'');
}
el('riskForm').addEventListener('input',updateRisk);el('riskForm').addEventListener('submit',e=>e.preventDefault());el('usePrice').onclick=()=>{const market=stats[symbol];if(RadarFresh.tickerRecent(market,Date.now())){el('riskEntry').value=market.lastPrice;updateRisk()}};
function scanRender(){
 const box=el('scanRows');box.replaceChildren();const fresh=Date.now()-scanAt<120000;
 for(const q of scanData){
  const tr=make('tr'),sym=make('td'),b=make('button',q.symbol,'scan-symbol');b.type='button';b.onclick=()=>{choose(q.symbol);el('advisor').scrollIntoView({behavior:'smooth',block:'start'})};sym.append(b);tr.append(sym);
  const cell=make('td','—');cell.dataset.scanPrice=q.symbol;tr.append(cell);
  const a=fresh&&isRecent(q.a,'15m')?q.a:null,h=fresh&&isRecent(q.h,'1h')?q.h:null;
  tr.append(make('td',a?dirName(a.direction):'—',a?trendClass(a.direction):''),make('td',h?dirName(h.direction):'—',h?trendClass(h.direction):''),make('td',a?fmt(a.r,1):'—'),make('td',a?fmt(a.vol,2)+'×':'—'));
  let label='Нет данных',cls='muted';if(a&&h){if(a.direction===h.direction&&a.direction!=='flat'){label=a.direction==='up'?'Согласованный рост':'Согласованное падение';cls=trendClass(a.direction)}else{label='Смешанный';cls='gold'}}
  tr.append(make('td',label,cls));box.append(tr)
 }
 updateScanPrices();
 if(!scanData.length){const tr=make('tr'),td=make('td','Добавь торговые пары в избранное.','muted');td.colSpan=7;tr.append(td);box.append(tr)}
}
function updateScanPrices(){for(const cell of el('scanRows').querySelectorAll('[data-scan-price]')){const s=stats[cell.dataset.scanPrice],fresh=RadarFresh.tickerRecent(s,Date.now());const text=fresh?price(s.lastPrice)+' / '+sign(s.priceChangePercent):'—';if(cell.textContent!==text)cell.textContent=text;cell.className=fresh?(+s.priceChangePercent>=0?'up':'down'):'muted'}}
async function runScan(){
 if(scanBusy)return;scanBusy=true;el('scanNow').disabled=true;set('scanStatus','Обновление 15м и 1ч по избранным парам…');
 const names=[...new Set([symbol,...watch])].filter(s=>typeof s==='string'&&/^[A-Z0-9]{1,30}USDT$/.test(s)).slice(0,12);
 try{
  scanData=await Promise.all(names.map(async symbol=>{
   const [x,y]=await Promise.allSettled([get('/fapi/v1/klines',{symbol,interval:'15m',limit:150}),get('/fapi/v1/klines',{symbol,interval:'1h',limit:150})]);
   const convert=(r,frame)=>r.status==='fulfilled'?analyzeRecent(r.value,frame):null;
   return {symbol,a:convert(x,'15m'),h:convert(y,'1h')};
  }));
  scanAt=Date.now();const ok=scanData.filter(x=>x.a&&x.h).length;
  set('scanStatus','Обновлено '+time(scanAt)+' UTC+5 · '+ok+'/'+names.length+' пар с полными данными. До 12 пар, автообновление раз в минуту.');
  scanRender()
 }finally{scanBusy=false;el('scanNow').disabled=false}
}
el('scanNow').onclick=runScan;
window.AssistantUI={update};
renderEvents();update(true);runScan();
setInterval(()=>{if(!document.hidden)runScan()},60000);
setInterval(()=>{if(scanAt&&!scanBusy&&Date.now()-scanAt>=120000){set('scanStatus','Данные сканера устарели. Обнови список.');scanRender()}},15000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)runScan()});
})();
