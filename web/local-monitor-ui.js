(function(){
'use strict';
if(!['localhost','127.0.0.1'].includes(location.hostname))return;
const el=id=>document.getElementById(id), panel=el('localMonitorPanel');
if(!panel)return;panel.hidden=false;
const formatAt=n=>Number.isFinite(n)?new Intl.DateTimeFormat('ru-RU',{timeZone:'Asia/Almaty',dateStyle:'short',timeStyle:'medium'}).format(n):'—';
const isFresh=(n,max)=>Number.isFinite(n)&&n<=Date.now()+5000&&Date.now()-n<=max;
const direction=d=>d==='up'?'Рост':d==='down'?'Снижение':d==='flat'?'Смешанный':'—';
const validSymbol=s=>typeof s==='string'&&/^[A-Z0-9]{1,30}USDT$/.test(s);
let pending=false;
function cell(row,value,cls){const c=document.createElement('td');c.textContent=value;if(cls)c.className=cls;row.append(c)}
function render(s){
 if(s.schemaVersion!==1||!Array.isArray(s.pairs)||s.pairs.length>6||!Array.isArray(s.events)||!Array.isArray(s.errors))throw Error('Некорректный снимок');
 const current=isFresh(s.completedAt,180000)&&['ok','partial'].includes(s.status);
 const status=s.status==='restricted'?'Binance ограничил доступ. Монитор остановил запросы без обхода.':s.status==='rate-limited'?'Биржа ограничила частоту запросов. Пауза перед повтором.':s.status==='starting'?'Первая проверка…':current?(s.status==='ok'?'Фоновый монитор работает':'Фоновый монитор: часть данных недоступна'):'Нет свежего фонового снимка';
 el('localStatus').textContent=status+(s.errors.length?' · ошибок: '+s.errors.length:'')+(s.storageError?' · журнал не сохранён':'');
 el('localStatus').className='note '+(current&&s.status==='ok'?'green':'gold');
 el('localTime').textContent=formatAt(s.completedAt);
 const telegram=s.telegram||{},configured=telegram.status==='ready'||telegram.status==='error';
 el('localTelegram').textContent=telegram.status==='ready'?('Telegram: '+(telegram.paused?'сигналы на паузе':'подключён')+' · '+({scalp:'скальпинг 1м/5м/15м',short:'краткосрочный 5м/15м/1ч',intraday:'внутридневной 15м/1ч/4ч'}[telegram.mode]||'режим не определён')+' · проверка каждые '+s.intervalSeconds+' сек после цикла · последняя отправка '+formatAt(telegram.lastSent)):telegram.status==='error'?'Telegram: ошибка настройки или отправки · проверь TELEGRAM-WINDOWS.cmd':'Telegram: не настроен';
 el('localTelegram').className='note '+(telegram.status==='ready'&&current?'green':'gold');
 const rows=el('localRows');rows.replaceChildren();
 for(const p of s.pairs){
  if(!validSymbol(p?.symbol))continue;
  const tr=document.createElement('tr');cell(tr,p.symbol);
  const t=p.ticker, valid=current&&t&&isFresh(t.at,180000)&&Number.isFinite(t.price)&&t.price>0&&Number.isFinite(t.changePct);
  cell(tr,valid?price(t.price)+' / '+sign(t.changePct):'—',valid?(t.changePct>=0?'up':'down'):'muted');
  for(const [frame,ms] of Object.entries({'15m':900000,'1h':3600000,'4h':14400000})){
   const f=p.frames?.[frame], d=current&&f&&Number.isFinite(f.closedAt)&&f.closedAt<Date.now()&&Date.now()-f.closedAt<=ms+90000?f.direction:null;
   cell(tr,direction(d),d==='up'?'up':d==='down'?'down':'muted');
  }
  const scenario=current&&configured?telegram.scenarios?.[p.symbol]?.state:null;cell(tr,['LONG','SHORT','WAIT'].includes(scenario)?scenario:'—',scenario==='LONG'?'up':scenario==='SHORT'?'down':'gold');
  rows.append(tr);
 }
 const history=el('localEvents');history.replaceChildren();
 for(const e of s.events.slice(0,12)){
  if(!validSymbol(e?.symbol)||!Number.isFinite(e.changePct)||!Number.isFinite(e.closedAt))continue;
  const p=document.createElement('p');p.className='note';p.textContent=formatAt(e.closedAt)+' · '+e.symbol+' · часовая свеча '+sign(e.changePct)+' · историческое наблюдение';history.append(p);
 }
 if(!history.children.length)history.textContent='Пока нет сохранённых изменений часовой свечи на 2% и более.';
}
async function refresh(){
 if(pending)return;pending=true;
 try{const r=await fetch('/api/local-monitor',{cache:'no-store',credentials:'omit',redirect:'error',signal:AbortSignal.timeout(4000)});if(!r.ok)throw Error();render(await r.json())}
 catch{el('localStatus').textContent='Локальный монитор не запущен. Запусти START-WINDOWS.cmd или START-MAC-LINUX.sh.';el('localStatus').className='note gold';el('localRows').replaceChildren();el('localTime').textContent='—';el('localTelegram').textContent='Telegram: монитор недоступен'}
 finally{pending=false}
}
el('localRefresh').onclick=refresh;refresh();setInterval(refresh,10000);
})();
