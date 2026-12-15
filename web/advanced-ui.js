(function(){
'use strict';
const events=[],seen=new Set();let connectState=false,connectedAt=0,selected='',lastRender=0,lastResult=null,testId=0;
const higherOf={'1m':'15m','5m':'15m','15m':'1h','1h':'4h','4h':'1d','1d':null};
function context(){
 const a=selectedAnalysis,higher=advisorFrames[TF.indexOf(higherOf[tf])],fresh=!!freshness()&&Date.now()-advisorUpdated<45000;
 return {a,higher,btc:btcAnalysis,isBtc:symbol==='BTCUSDT',fresh,funding:advisorFunding};
}
function answer(q){
 const c=context(),a=c.a,p=RadarAdvisor.evaluate(c);
 if(!p.ready)return 'Нет свежих подтверждённых данных для '+symbol+'. Подожди восстановления соединения. Не используй старый анализ.';
 let message='',qLower=q.toLowerCase();
 if(/тест|истори|стратег|бэктест/.test(qLower)){message='Историческая проверка EMA20/50 доступна ниже. Она использует закрытые свечи, вход по следующему открытию и заданные расходы. Результат не является прогнозом и не учитывает funding или ликвидацию.';}else if(/funding|фандинг|финансирован/.test(qLower)){message='Текущая ставка funding: '+(Number.isFinite(c.funding)?fmt(c.funding*100,5)+'% за период. При положительной ставке LONG обычно платит SHORT, при отрицательной — наоборот. Ставка может измениться, учитывай это при длительном удержании.':'нет свежих данных.')+' Не оценивай сделку только по funding.';}else if(/риск|стоп|плеч|размер|убыт/.test(qLower)&&!/ликвид/.test(qLower)){
  message='ATR '+fmt(a.atrPct,2)+'% за свечу. Поддержка '+price(a.support)+', сопротивление '+price(a.resistance)+'. Это наблюдаемые уровни, не готовые стопы. Калькулятор риска ниже позволяет оценить убыток с твоими входом, стопом и размером риска. Плечо повышает риск ликвидации; стоп может исполниться хуже.';
 }else if(/битко|bitcoin|btc/.test(qLower)){
  message='BTC (15м): '+(c.btc?dirName(c.btc.direction)+', RSI '+fmt(c.btc.r,1)+'.':'нет данных.')+' '+symbol+' ('+modes[tf]+'): '+dirName(a.direction)+'. '+(c.isBtc?'Сравни направление со старшими интервалами.':c.btc?.direction===a.direction&&a.direction!=='flat'?'Направления совпадают, но это не прогноз корреляции.':'Направления не подтверждают друг друга.');
 }else if(/уровн|пробо|поддерж|сопротив/.test(qLower)){
  message='По 20 предыдущим закрытым свечам поддержка '+price(a.support)+' и сопротивление '+price(a.resistance)+' USDT. Объём последней закрытой свечи '+fmt(a.vol,2)+'× среднего. Для наблюдения за пробоем важны закрытие за уровнем и объём, а не только касание.';
 }else if(/лонг|шорт|long|short|вход|сделк|куп|прод|тренд|анализ|направ|куда|рост|пад|что делать|ждать/.test(qLower)){
  message=p.title+'. '+p.description+' LONG: '+p.long.passed+'/'+p.long.tests.length+' условий; SHORT: '+p.short.passed+'/'+p.short.tests.length+'. Это счёт условий, не вероятность. '+p.warnings.join(' ');
 }else if(/ликвид/.test(qLower)){
  message='В ленте ниже показаны только принятые этой вкладкой снимки принудительных ордеров Binance. SELL — ликвидация LONG, BUY — SHORT. Отсутствие сообщения не доказывает отсутствие ликвидаций. Это не карта будущих уровней.';
 }else{
  message='Я помощник по правилам, а не языковая модель. Могу разобрать тренд, BTC, условия LONG/SHORT, уровни, риск и наблюдаемые ликвидации. '+p.title+'. '+p.description;
 }
 return symbol+' · '+modes[tf]+' · закрытая свеча '+time(a.last.end)+'\n'+message;
}
function addChat(role,text){
 const box=$('chatRows'),div=document.createElement('div');div.className='chat-msg '+role;const label=document.createElement('b');label.textContent=role==='user'?'Ты':'Рен';const p=document.createElement('p');p.textContent=text;div.append(label,p);box.append(div);while(box.children.length>30)box.firstChild.remove();box.scrollTop=box.scrollHeight;
}
function ask(q){q=q.trim().slice(0,300);if(q){addChat('user',q);addChat('bot',answer(q));}}
$('copyContext').onclick=async()=>{
 const c=context(),p=RadarAdvisor.evaluate(c);
 if(!p.ready){$('copyStatus').textContent='Нет свежих свечей; дождись обновления.';return}
 const a=c.a;
 const prompt='Проанализируй текущую ситуацию по '+symbol+' на Binance USDⓈ-M Perpetual. Я самостоятельно решаю, открывать ли сделку. Не гарантируй прибыль, не выдумывай факты. Данные панели UTC+5: '+time(Date.now())+'; закрытие свечи '+time(a.last.end)+', интервал '+modes[tf]+'; close '+price(a.last.c)+' USDT, EMA20 '+price(a.e20)+', EMA50 '+price(a.e50)+', RSI14 '+fmt(a.r,1)+', ATR '+fmt(a.atrPct,2)+'%, средний объём '+fmt(a.vol,2)+'×, поддержка '+price(a.support)+', сопротивление '+price(a.resistance)+'. '+answer('Какой тренд?')+'\n'+answer('Что с BTC?')+'\nМой вопрос: '+($('chatQuestion').value.trim()||'Какие признаки подтверждают рост, снижение или ожидание, и какие есть риски?');
 try{await navigator.clipboard.writeText(prompt);$('copyStatus').textContent='Скопировано. Вставь в этот чат ChatGPT.'}
 catch{$('copyStatus').textContent='Не удалось скопировать автоматически; текст выбран ниже.';const box=document.createElement('textarea');box.value=prompt;box.setAttribute('aria-label','Контекст для ChatGPT');box.rows=5;box.readOnly=true;const old=$('chatPanel').querySelector('[aria-label="Контекст для ChatGPT"]');if(old)old.remove();$('chatPanel').append(box);box.select()}
};
$('chatForm').onsubmit=e=>{e.preventDefault();ask($('chatQuestion').value);$('chatQuestion').value=''};
$('chatChips').onclick=e=>{if(e.target.dataset.q)ask(e.target.dataset.q)};
$('chatClear').onclick=()=>{$('chatRows').replaceChildren();addChat('bot','Выбери монету и спроси о направлении, BTC, уровнях или риске. Ответ учитывает свежие данные панели.')};
$('chatClear').click();
function drawEvents(){
 const now=Date.now(),data=events.filter(e=>e.symbol===symbol&&e.time>=now-15*60000&&e.time>=connectedAt);
 $('liqStatus').textContent=connectState?'● Поток подключён · с '+time(connectedAt):'○ Нет соединения · ожидание WebSocket';
 $('liqStatus').className='note '+(connectState?'green':'gold');
 const totals={long:0,short:0};data.forEach(e=>totals[e.side]+=e.notional);
 $('liqLong').textContent=data.length?fmt(totals.long)+' USDT':'—';$('liqShort').textContent=data.length?fmt(totals.short)+' USDT':'—';
 const rows=$('liqRows');rows.replaceChildren();
 data.slice(0,12).forEach(e=>{const tr=document.createElement('tr');[time(e.time),e.side.toUpperCase(),price(e.price),fmt(e.notional)].forEach((v,i)=>{const td=document.createElement('td');td.textContent=v;if(i===1)td.className=e.side==='long'?'down':'up';tr.append(td)});rows.append(tr)});
 $('liqEmpty').textContent=data.length?'':connectState?'Пока не получено снимков ликвидаций для выбранной пары.':'Подождите соединения с Binance.';
}
window.AdvancedUI={connection(s,ok){if(s!==selected){selected=s;events.length=0;seen.clear()}connectState=ok;if(ok)connectedAt=Date.now();drawEvents()},onForce(m){const e=RadarAdvanced.liquidation(m);if(!e||e.symbol!==symbol)return;const key=[e.symbol,e.side,e.time,e.qty,e.price].join('|');if(seen.has(key))return;seen.add(key);events.unshift(e);if(events.length>500){events.pop();seen.clear();events.forEach(x=>seen.add([x.symbol,x.side,x.time,x.qty,x.price].join('|')))}drawEvents()},update(){if(selected!==symbol){this.connection(symbol,false);lastResult=null;testId++;$('testRun').disabled=false;$('testStatus').textContent='Выбрана '+symbol+'. Запусти исторический тест.';$('testResults').hidden=true}if(Date.now()-lastRender>3000){lastRender=Date.now();drawEvents()}}};
function drawCurve(data){
 const cv=$('testChart'),rect=cv.getBoundingClientRect();if(!rect.width)return;const dpr=Math.min(devicePixelRatio||1,2),w=rect.width,h=rect.height;cv.width=w*dpr;cv.height=h*dpr;const ctx=cv.getContext('2d');ctx.scale(dpr,dpr);const lo=Math.min(1000,...data.map(x=>x.value)),hi=Math.max(1000,...data.map(x=>x.value)),range=Math.max(hi-lo,1);const y=n=>12+(hi-n)/range*(h-35);ctx.strokeStyle='#364255';ctx.setLineDash([4,4]);ctx.beginPath();ctx.moveTo(8,y(1000));ctx.lineTo(w-8,y(1000));ctx.stroke();ctx.setLineDash([]);ctx.strokeStyle='#35d5a2';ctx.lineWidth=2;ctx.beginPath();data.forEach((e,i)=>{const x=8+i/Math.max(1,data.length-1)*(w-16);if(i)ctx.lineTo(x,y(e.value));else ctx.moveTo(x,y(e.value));});ctx.stroke();ctx.fillStyle='#9cabc0';ctx.font='11px system-ui';ctx.fillText(fmt(hi)+' USDT',8,12);ctx.fillText(fmt(lo)+' USDT',8,h-4);
}
$('testForm').onsubmit=async e=>{e.preventDefault();const id=++testId,s=symbol,interval=$('testFrame').value,limit=+$('testCount').value,fee=+$('testFee').value,slip=+$('testSlip').value;$('testRun').disabled=true;$('testResults').hidden=true;$('testStatus').textContent='Загрузка завершённых свечей '+s+'…';try{const raw=await get('/fapi/v1/klines',{symbol:s,interval,limit:limit+1});if(id!==testId)return;const r=RadarAdvanced.backtest(closed(parse(raw)).slice(-limit),{feePct:fee,slippagePct:slip});lastResult=r;$('testStatus').textContent=s+' · '+modes[interval]+' · '+new Date(r.from).toLocaleString('ru-RU',{timeZone:'Asia/Almaty'})+' — '+new Date(r.to).toLocaleString('ru-RU',{timeZone:'Asia/Almaty'});set('testReturn',sign(r.returnPct),r.returnPct>=0?'up':'down');set('testDrawdown',fmt(r.maxDrawdown,2)+'%');set('testTrades',String(r.trades.length));set('testWin',r.trades.length?fmt(r.wins/r.trades.length*100,1)+'%':'—');$('testResults').hidden=false;drawCurve(r.curve)}catch(err){if(id===testId)$('testStatus').textContent='Тест не выполнен: '+err.message}finally{if(id===testId)$('testRun').disabled=false}};
new ResizeObserver(()=>{if(lastResult&&!$('testResults').hidden)drawCurve(lastResult.curve)}).observe($('testChart'));
window.AdvancedUI.update();
})();
