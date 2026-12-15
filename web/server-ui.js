(function(){
'use strict';
let updating=false,features={};const el=id=>document.getElementById(id);
const datetime=n=>n?new Intl.DateTimeFormat('ru-RU',{timeZone:'Asia/Almaty',dateStyle:'short',timeStyle:'short'}).format(n):'—';
async function request(){const r=await fetch('https://raw.githubusercontent.com/ItsalialtynZIZA/allrise-trading-radar/market-data/data/market.json',{cache:'no-store',signal:AbortSignal.timeout(15000)});if(!r.ok)throw new Error('Снимок GitHub ещё не опубликован (HTTP '+r.status+')');const snapshot=await r.json();if(snapshot.schemaVersion!==1||!Array.isArray(snapshot.pairs)||!Array.isArray(snapshot.news)||!Array.isArray(snapshot.newsSources)||!Array.isArray(snapshot.marketErrors))throw new Error('Некорректный формат снимка');return {snapshot,features:{storage:true,telegram:false}}}
function render(data){
 features=data.features||{};const s=data.snapshot;
 el('storageState').textContent='Публичный снимок GitHub';el('telegramState').textContent=features.telegram?'Настроен':'Не настроен';
 if(!s){el('serverStatus').textContent='Снимков ещё нет. Нажми «Обновить снимок».';return}
 el('serverTime').textContent=datetime(s.checkedAt);
 const age=Date.now()-(s.marketAt||0),fresh=s.marketFresh===true&&age>=-5000&&age<90*60000;
 el('serverStatus').textContent=(fresh?'Серверный снимок получен':'Нет свежих данных серверного снимка')+' · '+s.pairs.length+'/6 пар'+(s.marketSource?' · '+s.marketSource:'')+(s.marketErrors.length?' · ошибки: '+s.marketErrors.map(x=>x.symbol).join(', '):'');
 el('serverStatus').className='note '+(fresh?'green':'gold');
 const rows=el('serverRows');rows.replaceChildren();
 for(const p of s.pairs){if(!fresh||!p||!Number.isFinite(p.closedAt)||p.closedAt>Date.now()||Date.now()-p.closedAt>7200000||!Number.isFinite(p.price)||p.price<=0||!Number.isFinite(p.changePct))continue;const tr=document.createElement('tr');[p.symbol,price(p.price),sign(p.changePct),datetime(p.closedAt)].forEach((v,i)=>{const td=document.createElement('td');td.textContent=v;if(i===2)td.className=p.changePct>=0?'up':'down';tr.append(td)});rows.append(tr)}
 const spot=s.spotContext;el('spotFallback').textContent=spot?.ok===true&&spot.source==='Kraken Spot'&&Number.isFinite(spot.closedAt)&&spot.closedAt<=Date.now()&&Date.now()-spot.closedAt<7200000&&Number.isFinite(spot.price)&&spot.price>0&&Number.isFinite(spot.changePct)?'Резервный контекст · '+spot.source+' '+spot.symbol+': '+price(spot.price)+' USD, 1ч '+sign(spot.changePct)+' · '+datetime(spot.closedAt)+'. Это спотовый рынок другой биржи, не котировка Binance.':spot?'Резервный источник '+spot.source+' недоступен.':'';
 el('serverEvents').replaceChildren();
 for(const e of (s.events||[]).slice(0,4)){const div=document.createElement('p');div.className='note';div.textContent=datetime(e.at)+' · наблюдение: '+e.pairs.map(p=>p.symbol+' '+sign(p.changePct)).join(', ')+' (изменение за 1ч ≥ 2% по модулю)';el('serverEvents').append(div)}
 el('newsTime').textContent=s.newsAt?'Получено '+datetime(s.newsAt):'Не получено';el('newsSources').textContent=s.newsSources.map(x=>x.name+': '+(x.ok?'доступен':'недоступен')).join(' · ')+(s.newsFresh?'':' · сохранённые новости могут быть устаревшими');
 const news=el('newsRows');news.replaceChildren();
 for(const item of s.news){const card=document.createElement('article');card.className='newsrow';const a=document.createElement('a');a.textContent=item.title;let u;try{u=new URL(item.url);if(u.protocol!=='https:'||!['www.federalreserve.gov','www.sec.gov'].includes(u.hostname)||u.username||u.password)continue}catch{continue}a.href=u.href;a.target='_blank';a.rel='noopener noreferrer';const meta=document.createElement('div');meta.className='note';meta.textContent=item.source+' · '+item.topic+' · '+datetime(item.publishedAt);card.append(a,meta);news.append(card)}
 if(!s.news.length){const p=document.createElement('p');p.className='note';p.textContent='Нет доступных подходящих материалов от выбранных источников.';news.append(p)}
}
async function refresh(write=false){if(updating)return;updating=true;el('serverRefresh').disabled=true;try{render(await request(write?'/api/update':'/api/snapshot',write?{method:'POST'}:undefined))}catch(e){el('serverStatus').textContent='Серверный модуль: '+e.message;el('serverStatus').className='note gold';el('serverRows').replaceChildren();el('spotFallback').textContent='';}finally{updating=false;el('serverRefresh').disabled=false}}
el('serverRefresh').onclick=()=>refresh(true);
refresh();setInterval(()=>refresh(),60000);
})();
