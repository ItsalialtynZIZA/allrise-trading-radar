"""Closed-candle screening shared in meaning with web/advisor.js multiFrame.
No orders; price levels and the next review deadline are illustrative.
"""
import math

STEPS={'1m':60000,'5m':300000,'15m':900000,'1h':3600000,'4h':14400000,'1d':86400000}
def finite(value):
    return type(value) in (int,float) and math.isfinite(value)

def latest(a,tf,now):
    return (isinstance(a,dict) and a.get('direction') in ('up','down','flat')
        and a.get('closedAt')==now//STEPS[tf]*STEPS[tf]-1
        and all(finite(a.get(k)) for k in ('close','open','r','vol','atr','support','resistance'))
        and a['close']>0 and a['open']>0 and 0<=a['r']<=100 and a['vol']>=0
        and a['atr']>0 and 0<a['support']<=a['resistance'])

MODES={'scalp':('15m','5m','1m'),'short':('1h','15m','5m'),'intraday':('4h','1h','15m')}
MODE_NAMES={'scalp':'Скальпинг · 1м / 5м / 15м','short':'Краткосрочный · 5м / 15м / 1ч','intraday':'Внутридневной · 15м / 1ч / 4ч'}
FRAME_NAMES={'1m':'1м','5m':'5м','15m':'15м','1h':'1ч','4h':'4ч'}
HORIZONS={'scalp':'1–5 минут','short':'5–30 минут','intraday':'30 минут – 4 часа'}
def review(pair,btc,now,blocked=False,mode='short'):
    slow,mid,fast=MODES[mode]
    btc_frame=mid
    frames=pair.get('frames') or {}
    t=pair.get('ticker') or {}
    def wait(reason,available=True):
        return {'state':'WAIT','reason':reason,'available':available}
    if (blocked or any(not latest(frames.get(tf),tf,now) for tf in (slow,mid,fast))
            or not finite(t.get('price')) or t['price']<=0 or not finite(t.get('at'))
            or not -5000<=now-t['at']<=(20000 if mode=='scalp' else 45000)):
        return wait('Нет свежих данных по трём интервалам или котировке.',False)
    h,m,a=(frames[tf] for tf in (slow,mid,fast))
    side=h['direction'];up=side=='up'
    reasons=[]
    if side=='flat' or any(x['direction']!=side for x in (m,a)):
        reasons.append('Тренды '+ '/'.join(FRAME_NAMES[t] for t in (slow,mid,fast))+' расходятся.')
    if pair.get('symbol')!='BTCUSDT':
        if not latest(btc,btc_frame,now):return wait('Нет свежего контекста BTC ('+FRAME_NAMES[btc_frame]+').',False)
        if btc['direction']!=side:reasons.append('BTC '+FRAME_NAMES[btc_frame]+' не совпадает.')
    if a['vol']<1.5 or m['vol']<0.8:reasons.append('Недостаточный объём.')
    if side=='flat' or (up and (a['r']>=70 or m['r']>=70)) or (not up and (a['r']<=30 or m['r']<=30)):
        reasons.append('Фильтр RSI не пройден.')
    level=a['resistance'] if up else a['support']
    broken=(a['close']>level and a['close']>a['open']) if up else (a['close']<level and a['close']<a['open'])
    if not broken:reasons.append('Нет направленного пробоя закрытой свечой '+FRAME_NAMES[fast]+'.')
    price=t['price']
    held=price>level if up else price<level
    if not held or abs(price-level)>a['atr']:reasons.append('Цена не удерживает уровень или ушла дальше 1 ATR.')
    if reasons:return wait(' '.join(reasons))
    stop=level-a['atr']/2 if up else level+a['atr']/2
    risk=abs(price-stop)
    target=price+2*risk if up else price-2*risk
    if not all(finite(v) and v>0 for v in (stop,target,risk)):
        return wait('Нельзя построить положительные условные уровни.')
    warnings=[]
    day=frames.get('1d')
    if latest(day,'1d',now) and (day['r']>=70 if up else day['r']<=30):
        warnings.append(f"Дневной RSI {day['r']:.1f}: риск резкой коррекции/отскока.")
    funding=pair.get('funding')
    if finite(funding) and abs(funding)>=0.0005:
        warnings.append(f"Повышенный funding {funding*100:.4f}% за период.")
    elif not finite(funding):
        warnings.append('Funding недоступен — проверь самостоятельно.')
    return {'state':'LONG' if up else 'SHORT','available':True,'reason':'Тренды, BTC, RSI, объём и пробой совпали.',
        'mode':mode,'fastFrame':fast,'midFrame':mid,'closedAt':a['closedAt'],'reviewUntil':a['closedAt']+STEPS[fast]+1,
        'price':price,'level':level,'zoneLow':level if up else max(0,level-a['atr']),
        'zoneHigh':level+a['atr'] if up else level,'stop':stop,'target':target,
        'riskPct':risk/price*100,'vol5':a['vol'],'vol15':m['vol'],'rsi5':a['r'],'rsi15':m['r'],'warnings':warnings}
