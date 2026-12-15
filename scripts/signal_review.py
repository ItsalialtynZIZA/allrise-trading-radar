"""Closed-candle screening shared in meaning with web/advisor.js multiFrame.
No orders; price levels and the next review deadline are illustrative.
"""
import math

STEPS={'5m':300000,'15m':900000,'1h':3600000,'4h':14400000,'1d':86400000}
def finite(value):
    return type(value) in (int,float) and math.isfinite(value)

def latest(a,tf,now):
    return (isinstance(a,dict) and a.get('direction') in ('up','down','flat')
        and a.get('closedAt')==now//STEPS[tf]*STEPS[tf]-1
        and all(finite(a.get(k)) for k in ('close','open','r','vol','atr','support','resistance'))
        and a['close']>0 and a['open']>0 and 0<=a['r']<=100 and a['vol']>=0
        and a['atr']>0 and 0<a['support']<=a['resistance'])

def review(pair,btc,now,blocked=False):
    frames=pair.get('frames') or {}
    t=pair.get('ticker') or {}
    def wait(reason,available=True):
        return {'state':'WAIT','reason':reason,'available':available}
    if (blocked or any(not latest(frames.get(tf),tf,now) for tf in ('1h','15m','5m'))
            or not finite(t.get('price')) or t['price']<=0 or not finite(t.get('at'))
            or not -5000<=now-t['at']<=45000):
        return wait('Нет свежих данных по трём интервалам или котировке.',False)
    h,m,a=(frames[tf] for tf in ('1h','15m','5m'))
    side=h['direction'];up=side=='up'
    reasons=[]
    if side=='flat' or any(x['direction']!=side for x in (m,a)):
        reasons.append('Тренды 1ч/15м/5м расходятся.')
    if pair.get('symbol')!='BTCUSDT':
        if not latest(btc,'15m',now):return wait('Нет свежего контекста BTC (15м).',False)
        if btc['direction']!=side:reasons.append('BTC 15м не совпадает.')
    if a['vol']<1.5 or m['vol']<0.8:reasons.append('Недостаточный объём.')
    if side=='flat' or (up and (a['r']>=70 or m['r']>=70)) or (not up and (a['r']<=30 or m['r']<=30)):
        reasons.append('Фильтр RSI не пройден.')
    level=a['resistance'] if up else a['support']
    broken=(a['close']>level and a['close']>a['open']) if up else (a['close']<level and a['close']<a['open'])
    if not broken:reasons.append('Нет направленного пробоя закрытой свечой 5м.')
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
        'closedAt':a['closedAt'],'reviewUntil':a['closedAt']+STEPS['5m']+1,
        'price':price,'level':level,'zoneLow':level if up else max(0,level-a['atr']),
        'zoneHigh':level+a['atr'] if up else level,'stop':stop,'target':target,
        'riskPct':risk/price*100,'vol5':a['vol'],'vol15':m['vol'],'rsi5':a['r'],'rsi15':m['r'],'warnings':warnings}
