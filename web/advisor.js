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
root.RadarAdvisor={evaluate,risk};
if(typeof module!=='undefined')module.exports=root.RadarAdvisor;
})(typeof window!=='undefined'?window:globalThis);
