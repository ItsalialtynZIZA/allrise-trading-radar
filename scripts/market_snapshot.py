"""Public observations only. The script cannot send exchange orders."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlparse, urlencode, urljoin
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
import argparse, json, math, time, xml.etree.ElementTree as ET

PAIRS = ('BTCUSDT','ETHUSDT','SOLUSDT','BNBUSDT','XRPUSDT','DOGEUSDT')
FEEDS = (
    ('ФРС США','https://www.federalreserve.gov/feeds/press_monetary.xml','Денежная политика'),
    ('SEC','https://www.sec.gov/news/pressreleases.rss','Регулирование'),
)
HOSTS = {'fapi.binance.com','www.federalreserve.gov','www.sec.gov','api.kraken.com'}
LIMIT = 1_000_000

class SameHostRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = urlparse(req.full_url), urlparse(newurl)
        if new.scheme != 'https' or new.hostname != old.hostname or new.username or new.password:
            raise ValueError('Redirect refused')
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def fetch(url):
    u = urlparse(url)
    if u.scheme != 'https' or u.hostname not in HOSTS or u.username or u.password or u.port not in (None,443):
        raise ValueError('Unexpected source URL')
    request = Request(url, headers={'User-Agent':'ALLRISE Trading Radar/1.0 public market research','Accept':'application/json, application/rss+xml, application/xml, text/xml'})
    with build_opener(SameHostRedirect()).open(request, timeout=10) as response:
        data = response.read(LIMIT+1)
    if len(data)>LIMIT: raise ValueError('Response too large')
    return data

def clean_error(exc):
    if isinstance(exc, HTTPError): return 'HTTP '+str(exc.code)
    if isinstance(exc, (TimeoutError, URLError)): return 'Network/timeout'
    return type(exc).__name__

def milli_now(): return int(time.time()*1000)

def candle_summary(rows, now):
    if not isinstance(rows,list) or len(rows)>10: raise ValueError('Invalid candle array')
    closed=[]
    for row in rows:
        if not isinstance(row,list) or len(row)<7: continue
        try:
            t, end, price = int(row[0]), int(row[6]), float(row[4])
        except (ValueError, TypeError, OverflowError): continue
        if end-t != 3599999 or end >= now or not math.isfinite(price) or price<=0: continue
        closed.append((t,end,price))
    closed.sort()
    if len(closed)<2: raise ValueError('Insufficient candles')
    a,b=closed[-1],closed[-2]
    if a[0]-b[0]!=3600000 or now-a[1]>7200000: raise ValueError('Stale or discontinuous candles')
    return {'price':a[2],'changePct':(a[2]/b[2]-1)*100,'closedAt':a[1]}

def market_one(symbol, now):
    try:
        raw=fetch('https://fapi.binance.com/fapi/v1/klines?'+urlencode({'symbol':symbol,'interval':'1h','limit':4}))
        summary=candle_summary(json.loads(raw), now)
        return {'symbol':symbol, **summary,'source':'Binance Futures · GitHub'}, None
    except Exception as exc:
        return None, {'symbol':symbol,'error':clean_error(exc)}

def feed_items(raw, source):
    name, origin, topic=source
    if len(raw)>LIMIT or b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper(): raise ValueError('Unsafe RSS')
    root=ET.fromstring(raw)
    if root.tag.lower().split('}')[-1] not in ('rss','rdf'): raise ValueError('Expected RSS')
    items=[]
    for elem in root.findall('.//item')[:60]:
        title=' '.join((elem.findtext('title') or '').split())[:280]
        if name=='SEC' and not any(w in title.lower() for w in ('crypto','bitcoin','digital asset','blockchain','token','stablecoin','ether')): continue
        link=urljoin(origin,(elem.findtext('link') or '').strip())
        u=urlparse(link)
        if not title or u.scheme!='https' or u.hostname!=urlparse(origin).hostname or u.username or u.password or u.port not in (None,443): continue
        try:
            date=parsedate_to_datetime(elem.findtext('pubDate') or '')
            published=int(date.timestamp()*1000)
        except (ValueError,TypeError,OverflowError): continue
        if published<=0 or published>milli_now()+86400000: continue
        items.append({'title':title,'url':link,'publishedAt':published,'source':name,'topic':topic})
    return items[:20]

def news_one(source):
    try: return feed_items(fetch(source[1]),source), {'name':source[0],'ok':True,'error':None}
    except Exception as exc: return [], {'name':source[0],'ok':False,'error':clean_error(exc)}

def spot_context(now):
    try:
        data=json.loads(fetch('https://api.kraken.com/0/public/OHLC?'+urlencode({'pair':'XBTUSD','interval':60,'since':now//1000-14400})))
        if data.get('error'): raise ValueError('Source API error')
        rows=next(v for k,v in data.get('result',{}).items() if k!='last' and isinstance(v,list))
        closed=[x for x in rows if len(x)>4 and int(x[0])*1000+3600000<=now]
        a,b=closed[-1],closed[-2]
        price,previous=float(a[4]),float(b[4]); stamp=int(a[0])*1000+3599999
        if not all(math.isfinite(x) and x>0 for x in (price,previous)) or now-stamp>7200000 or int(a[0])-int(b[0])!=3600: raise ValueError('Invalid spot candles')
        return {'ok':True,'symbol':'BTC/USD','price':price,'changePct':(price/previous-1)*100,'closedAt':stamp,'source':'Kraken Spot','currency':'USD'}
    except Exception as exc: return {'ok':False,'source':'Kraken Spot','error':clean_error(exc)}

def collect(allow_binance=True):
    now=milli_now()
    with ThreadPoolExecutor(max_workers=8) as pool:
        results=[pool.submit(market_one,s,now) for s in PAIRS] if allow_binance else []
        feeds=[pool.submit(news_one,f) for f in FEEDS]
        market=[f.result() for f in results]; news=[f.result() for f in feeds]
    pairs=[x[0] for x in market if x[0] is not None]
    errors=[x[1] for x in market if x[1] is not None] if allow_binance else [{'symbol':s,'error':'Binance returned HTTP 451 on GitHub-hosted runner; disabled there'} for s in PAIRS]
    items=sorted([i for f in news for i in f[0]],key=lambda x:x['publishedAt'],reverse=True)[:15]
    sources=[f[1] for f in news]
    eventpairs=[p for p in pairs if abs(p['changePct'])>=2]
    return {'schemaVersion':1,'checkedAt':now,'marketAt':now if pairs else None,'marketFresh':bool(pairs),'marketSource':'Binance Futures · GitHub' if pairs else None,'pairs':pairs,'marketErrors':errors,'spotContext':None if pairs else spot_context(now),'newsAt':now if any(s['ok'] for s in sources) else None,'newsFresh':any(s['ok'] for s in sources),'news':items,'newsSources':sources,'events':[{'at':now,'pairs':eventpairs}] if eventpairs else []}

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);parser.add_argument('--github-hosted',action='store_true',help='Use only permitted fallback context and news on GitHub-hosted runner');args=parser.parse_args()
    snapshot=collect(allow_binance=not args.github_hosted)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(snapshot,ensure_ascii=False,allow_nan=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'pairs':len(snapshot['pairs']),'news':len(snapshot['news']),'errors':snapshot['marketErrors'],'spot':bool((snapshot.get('spotContext') or {}).get('ok'))},ensure_ascii=False))

if __name__=='__main__': main()
