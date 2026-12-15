(function(root){
'use strict';
const direction=(value,side)=>value?value.direction===side:null;
const result=(name,ok,detail)=>({name,ok,detail});
function plan(a,higher,btc,isBtc,side){
  const up=side==='up',level=up?a.resistance:a.support;
  const move=up?a.last.c>a.last.o:a.last.c<a.last.o;
  const broken=up?a.last.c>level:a.last.c<level;
  const tests=[
    result('Тренд на выбранном интервале',direction(a,side),a.direction),
    result('Тренд на старшем интервале',direction(higher,side),higher?.direction||'нет данных'),
    ...(!isBtc?[result('Направление BTC · 15м',direction(btc,side),btc?.direction||'нет данных')]:[]),
    result('Свеча и повышенный объём',move&&a.vol>=1.2,`${a.vol.toFixed(2)}×`),
    result('Закрытие за уровнем',broken,level)
  ];
  return {side,level,tests,known:tests.filter(x=>x.ok!==null).length,passed:tests.filter(x=>x.ok===true).length,broken,volumeConfirmed:move&&a.vol>=1.2};
}
function evaluate({a,higher=null,btc=null,isBtc=false,fresh=false,funding=null}){
  if(!fresh||!a||!a.last||!Number.isFinite(a.r)||!Number.isFinite(a.atr)||!Number.isFinite(a.vol))return {ready:false,reason:'Нет свежих завершённых свечей. Анализ приостановлен.'};
  const long=plan(a,higher,btc,isBtc,'up'),short=plan(a,higher,btc,isBtc,'down');
  const warnings=[];
  const side=a.direction;
  const opposite=side==='up'?'down':'up';
  if(a.direction==='flat')warnings.push('Цена и EMA не подтверждают единый тренд.');
  if(!higher)warnings.push('Нет данных старшего интервала: межтаймфреймовая проверка невозможна.');
  else if(side!=='flat'&&higher.direction!==side)warnings.push('Старший интервал не подтверждает выбранный тренд.');
  if(!isBtc&&!btc)warnings.push('Тренд BTC пока недоступен.');
  else if(!isBtc&&side!=='flat'&&btc?.direction===opposite)warnings.push('BTC направлен противоположно выбранной монете.');
  if(a.r>=70)warnings.push('RSI ≥ 70: движение уже сильное; возможна коррекция, но разворот не гарантирован.');
  if(a.r<=30)warnings.push('RSI ≤ 30: движение уже сильное; возможен отскок, но разворот не гарантирован.');
  if(a.vol<0.8)warnings.push('Объём последней закрытой свечи ниже 0,8× среднего; пробой может оказаться слабым.');
  if(a.atrPct>=3)warnings.push('ATR ≥ 3% цены за свечу: повышенная волатильность по условному порогу панели.');
  if(Number.isFinite(funding)&&Math.abs(funding)>=0.0005)warnings.push('Funding по модулю ≥ 0,05% за расчётный период: удержание позиции может быть затратнее.');
  const aligned=side!=='flat'&&higher?.direction===side&&(isBtc||btc?.direction===side);
  let title='Ждать подтверждения',klass='gold',state='wait',description='Противоречивых или недостаточных признаков больше, чем убедительных подтверждений одного направления.';
  let event=null;
  if(aligned){
    const p=side==='up'?long:short;
    klass=side==='up'?'up':'down';state=side;
    title=side==='up'?'Приоритет наблюдения: LONG':'Приоритет наблюдения: SHORT';
    description='Выбранный и старший интервалы согласованы'+(!isBtc?' с направлением BTC':'')+'. Это состояние рынка, не рекомендация входить немедленно.';
    if(p.broken&&p.volumeConfirmed){
      title=side==='up'?'Наблюдается подтверждённый рост':'Наблюдается подтверждённое снижение';
      description='Закрытая свеча вышла за диапазон предыдущих 20 свечей, объём ≥ 1,2× среднего, направления согласованы. Ложный пробой всё равно возможен.';
      event=side;
    }else if(p.broken){description+=' Уровень пройден, но объём не подтвердил пробой.'}
    else {description+=' Для проверки пробоя дождись закрытия свечи за отмеченным уровнем.'}
    if((side==='up'&&a.r>=70)||(side==='down'&&a.r<=30)){
      title=side==='up'?'Рост, но возможен перегрев':'Падение, но возможен отскок';
      description+=' Не считай высокий/низкий RSI гарантией разворота.';klass='gold';state='wait';event=null;
    }
  }
  return {ready:true,title,klass,state,description,long,short,warnings,event};
}
function risk({capital,riskPct,entry,stop,target,side,feePct=0}){
  const vals=[capital,riskPct,entry,stop,target,feePct];
  if(!vals.every(Number.isFinite)||capital<=0||riskPct<=0||riskPct>100||entry<=0||stop<=0||target<=0||feePct<0||feePct>5)return {ok:false,error:'Заполни положительные значения; комиссия за сторону от 0 до 5%.'};
  if(side!=='long'&&side!=='short')return {ok:false,error:'Выбери LONG или SHORT.'};
  if(side==='long'?(stop>=entry||target<=entry):(stop<=entry||target>=entry))return {ok:false,error:side==='long'?'Для LONG: стоп ниже входа, цель выше входа.':'Для SHORT: стоп выше входа, цель ниже входа.'};
  const fee=feePct/100, budget=capital*riskPct/100;
  const lossUnit=Math.abs(entry-stop)+(entry+stop)*fee;
  const gainUnit=Math.abs(target-entry)-(entry+target)*fee;
  const quantity=budget/lossUnit,notional=quantity*entry,gain=quantity*gainUnit,rr=gain/budget;
  if(![quantity,notional,gain,rr].every(Number.isFinite))return {ok:false,error:'Значения выходят за диапазон расчёта.'};
  return {ok:true,budget,quantity,notional,gain,rr,stopPct:Math.abs(entry-stop)/entry*100,feeStop:quantity*(entry+stop)*fee,feeTarget:quantity*(entry+target)*fee};
}
/* Fixed timeframe review; conservative rules, not a probability or order instruction. */
function multiFrame({frames={},btc=null,isBtc=false,price=null,updated=0,now=Date.now(),funding=null,blocked=false}={}){
 const intervals={'1h':3600000,'15m':900000,'5m':300000,'1d':86400000};
 const latest=(a,tf)=>!!a&&['up','down','flat'].includes(a.direction)&&a.last?.end===Math.floor(now/intervals[tf])*intervals[tf]-1&&[a.last.c,a.last.o,a.r,a.vol,a.atr,a.support,a.resistance].every(Number.isFinite)&&a.last.c>0&&a.last.o>0&&a.r>=0&&a.r<=100&&a.vol>=0&&a.atr>0&&a.support>0&&a.resistance>=a.support;
 const context=!blocked&&Number.isFinite(now)&&Number.isFinite(updated)&&updated>0&&updated<=now+5000&&now-updated<=45000;
 const rows=['1h','15m','5m'].map(tf=>({tf,direction:context&&latest(frames[tf],tf)?frames[tf].direction:null,r:context&&latest(frames[tf],tf)?frames[tf].r:null,vol:context&&latest(frames[tf],tf)?frames[tf].vol:null}));
 const checks=[],warnings=[];
 const add=(label,ok,detail)=>checks.push({label,ok,detail});
 const wait=()=>({state:'wait',rows,checks,warnings,levels:null,at:context?updated:null});
 if(!context||rows.some(x=>!x.direction)||!Number.isFinite(price)||price<=0){
  add('Свежие данные',false,'Нужны свежая котировка и последние закрытые свечи 1ч, 15м и 5м.');
  return wait();
 }
 add('Свежие данные',true,'Последние закрытые свечи всех трёх интервалов.');
 const a=frames['5m'],m=frames['15m'],side=frames['1h'].direction,up=side==='up';
 const aligned=side!=='flat'&&rows.every(x=>x.direction===side);
 add('Тренд 1ч → 15м → 5м',aligned,aligned?(up?'Все вверх':'Все вниз'):'Тренды расходятся или есть боковик.');
 const btcOk=isBtc||latest(btc,'15m')&&side!=='flat'&&btc.direction===side;
 add('BTC · 15м',btcOk,isBtc?'Выбрана пара BTCUSDT':!latest(btc,'15m')?'Нет свежей свечи BTC':btcOk?'Направление совпадает':'Направление не совпадает.');
 const volume=a.vol>=1.5&&m.vol>=0.8;
 add('Объём',volume,'5м: '+a.vol.toFixed(2)+'× (нужно ≥ 1,5×); 15м: '+m.vol.toFixed(2)+'× (нужно ≥ 0,8×).');
 const momentum=side!=='flat'&&(up?a.r<70:m.r>30&&a.r>30)&&(up?m.r<70:true);
 add('RSI 5м / 15м',momentum,a.r.toFixed(1)+' / '+m.r.toFixed(1)+(momentum?' · фильтр пройден':' · фильтр перегрева/перепроданности не пройден.'));
 const level=up?a.resistance:a.support,broken=side!=='flat'&&(up?a.last.c>level&&a.last.c>a.last.o:a.last.c<level&&a.last.c<a.last.o);
 add('Пробой закрытой свечой 5м',broken,broken?'Свеча закрылась за предыдущим диапазоном 20 свечей.':'Нет направленного закрытия за диапазоном.');
 const held=broken&&(up?price>level:price<level);
 const distance=Math.abs(price-level);
 const near=held&&distance<=a.atr;
 add('Цена после пробоя',near,!held?'Цена не удерживает пробой.':near?'Цена в пределах 1 ATR от уровня.':'Цена ушла дальше 1 ATR от уровня.');
 const d=frames['1d'];if(latest(d,'1d')&&(up?d.r>=70:side==='down'&&d.r<=30))warnings.push('Дневной RSI '+d.r.toFixed(1)+': возможна резкая коррекция/отскок; не является прогнозом.');
 if(Number.isFinite(funding)&&Math.abs(funding)>=0.0005)warnings.push('Повышенный по условному порогу funding ('+(funding*100).toFixed(4)+'%): проверь стоимость удержания позиции.');
 if(checks.some(x=>!x.ok))return wait();
 const stop=up?level-0.5*a.atr:level+0.5*a.atr,risk=Math.abs(price-stop),target=up?price+2*risk:price-2*risk;
 if(![stop,target,risk].every(Number.isFinite)||stop<=0||target<=0||risk<=0){
  add('Пример риска',false,'Нельзя построить положительные условные уровни.');
  return wait();
 }
 return {state:up?'long':'short',rows,checks,warnings,at:updated,levels:{level,reference:price,stop,target,riskPct:risk/price*100,zoneMin:up?level:Math.max(0,level-a.atr),zoneMax:up?level+a.atr:level}};
}
root.RadarAdvisor={evaluate,risk,multiFrame};
if(typeof module!=='undefined')module.exports=root.RadarAdvisor;
})(typeof window!=='undefined'?window:globalThis);
