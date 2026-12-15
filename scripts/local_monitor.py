"""Local-only Binance Futures observer; no Binance credentials, orders, or remote system control."""
import argparse
import json
import logging
from logging.handlers import RotatingFileHandler
import math
import os
import re
import tempfile
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from market_snapshot import PAIRS, fetch, clean_error, milli_now
from signal_review import STEPS, MODES
from telegram_alerts import Alerts, load_config, TelegramError
from telegram_menu import Menu, read_controls, defaults

ROOT = Path(__file__).resolve().parents[1]
FRAMES = STEPS
BASE_FRAMES = ('15m','1h','4h')
SIGNAL_FRAMES = ('5m','15m','1h','4h','1d')
INTERVAL = 60
TELEGRAM_INTERVAL = 15
MAX_AGE = 180000
LOG = logging.getLogger('allrise.monitor')
FILES = {'/':'index.html', '/index.html':'index.html', **{
    '/'+name:name for name in ('style.css','analysis.js','app.js','advisor.js','advisor-ui.js',
    'advanced.js','advanced-ui.js','server-ui.js','freshness.js','local-monitor-ui.js')}}
SECURITY = {'Cache-Control':'no-store', 'X-Content-Type-Options':'nosniff',
    'Referrer-Policy':'no-referrer', 'X-Frame-Options':'DENY',
    'Permissions-Policy':'camera=(), microphone=(), geolocation=(), payment=()',
    'Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self' https://fapi.binance.com wss://fstream.binance.com https://raw.githubusercontent.com; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"}

def number(value):
    if isinstance(value,bool): raise ValueError('Invalid number')
    n=float(value)
    if not math.isfinite(n): raise ValueError('Invalid number')
    return n

def ema(values, length):
    out=sum(values[:length])/length
    for x in values[length:]: out+=(x-out)*2/(length+1)
    return out

def analyze(rows, frame, now):
    step=FRAMES[frame]
    if not isinstance(rows,list) or not 51<=len(rows)<=200: raise ValueError('Invalid candle count')
    closed=[]
    for row in rows:
        if not isinstance(row,list) or len(row)<7: raise ValueError('Invalid candle')
        t,end=int(row[0]),int(row[6])
        o,h,l,c,v=map(number,row[1:6])
        if t%step or end!=t+step-1 or not 0<l<=min(o,c)<=max(o,c)<=h or v<0: raise ValueError('Invalid OHLC')
        if end<now: closed.append((t,end,c,o,h,l,v))
    if len(closed)<51 or any(b[0]-a[0]!=step for a,b in zip(closed,closed[1:])): raise ValueError('Missing candles')
    last=closed[-1]
    if not 0<now-last[1]<=step+90000: raise ValueError('Stale candles')
    values=[x[2] for x in closed]
    e20,e50=ema(values,20),ema(values,50)
    direction='up' if last[2]>e20>e50 else 'down' if last[2]<e20<e50 else 'flat'
    changes=[b-a for a,b in zip(values,values[1:])]
    gain=sum(max(0,x) for x in changes[:14])/14
    loss=sum(max(0,-x) for x in changes[:14])/14
    for x in changes[14:]:
        gain=(gain*13+max(0,x))/14;loss=(loss*13+max(0,-x))/14
    r=50 if gain==loss==0 else 100 if loss==0 else 100-100/(1+gain/loss)
    tr=[max(b[4]-b[5],abs(b[4]-a[2]),abs(b[5]-a[2])) for a,b in zip(closed,closed[1:])]
    atr=sum(tr[:14])/14
    for x in tr[14:]:atr=(atr*13+x)/14
    hist=closed[-21:-1]
    average=sum(x[6] for x in hist)/len(hist)
    return {'direction':direction,'closedAt':last[1],'close':last[2],'open':last[3],
            'changePct':(last[2]/closed[-2][2]-1)*100,
            'r':r,'atr':atr,'vol':last[6]/(average or 1), 'support':min(x[5] for x in hist),'resistance':max(x[4] for x in hist)}

def ticker(raw,symbol,now):
    if not isinstance(raw,dict) or raw.get('symbol')!=symbol: raise ValueError('Wrong ticker')
    p=number(raw['lastPrice']); change=number(raw['priceChangePercent']); stamp=int(raw['closeTime'])
    if p<=0 or not -5000<=now-stamp<=90000: raise ValueError('Stale ticker')
    return {'price':p,'changePct':change,'at':stamp}

def api(path, params):
    if path not in ('/fapi/v1/klines','/fapi/v1/ticker/24hr','/fapi/v1/premiumIndex'): raise ValueError('Unknown endpoint')
    return json.loads(fetch('https://fapi.binance.com'+path+'?'+urlencode(params)))

def initial(symbols):
    return {'schemaVersion':1,'source':'Binance Futures · локальный монитор','checkedAt':None,
        'completedAt':None,'intervalSeconds':INTERVAL,'status':'starting','pairs':[],
        'errors':[],'events':[],'symbols':list(symbols)}

def collect(symbols, previous, request=api, clock=milli_now, signals=False, mode="short"):
    state=initial(symbols);state['checkedAt']=clock()
    state['intervalSeconds']=TELEGRAM_INTERVAL if signals else INTERVAL
    signal_frames=('1m',*SIGNAL_FRAMES) if mode=='scalp' else SIGNAL_FRAMES
    btc_frame=MODES[mode][1]
    history=previous.get('events',[]) if isinstance(previous,dict) else []
    state['events']=list(history)[:100]
    keys={e['key'] for e in state['events'] if isinstance(e,dict) and 'key' in e}
    blocked=None;cooldown=0
    for symbol in symbols:
        if blocked: break
        pair={'symbol':symbol,'ticker':None,'frames':{}}
        for frame in (('ticker',*signal_frames,'funding') if signals else ('ticker',*BASE_FRAMES)):
            try:
                if frame=='ticker':
                    value=request('/fapi/v1/ticker/24hr',{'symbol':symbol})
                    pair['ticker']=ticker(value,symbol,clock())
                elif frame=='funding':
                    raw=request('/fapi/v1/premiumIndex',{'symbol':symbol})
                    if raw.get('symbol')!=symbol:raise ValueError('Wrong funding symbol')
                    pair['funding']=number(raw['lastFundingRate'])
                else:
                    raw=request('/fapi/v1/klines',{'symbol':symbol,'interval':frame,'limit':180 if signals else 150})
                    pair['frames'][frame]=analyze(raw,frame,clock())
            except Exception as exc:
                state['errors'].append({'symbol':symbol,'frame':frame,'error':clean_error(exc)})
                if isinstance(exc,HTTPError) and exc.code in (403,451,418,429):
                    blocked=exc.code
                    try: delay=int(exc.headers.get('Retry-After','0')) if exc.headers else 0
                    except (TypeError,ValueError): delay=0
                    cooldown=0 if blocked in (403,451) else min(3600,max(900 if blocked==418 else 120,delay))
                    break
        state['pairs'].append(pair)
        hourly=pair['frames'].get('1h')
        if hourly and abs(hourly['changePct'])>=2:
            key=symbol+':'+str(hourly['closedAt'])
            if key not in keys:
                state['events'].insert(0,{'key':key,'symbol':symbol,'frame':'1h','closedAt':hourly['closedAt'],
                 'changePct':hourly['changePct'],'direction':hourly['direction']})
                keys.add(key)
    if signals and not blocked and any(s!='BTCUSDT' for s in symbols):
        state['btcContext']=next((p['frames'].get(btc_frame) for p in state['pairs'] if p['symbol']=='BTCUSDT'),None)
        if 'BTCUSDT' not in symbols:
            try:
                state['btcContext']=analyze(request('/fapi/v1/klines',{'symbol':'BTCUSDT','interval':btc_frame,'limit':180}),btc_frame,clock())
            except Exception as exc:
                state['errors'].append({'symbol':'BTCUSDT','frame':btc_frame,'error':clean_error(exc)})
                if isinstance(exc,HTTPError) and exc.code in (403,451,418,429):
                    blocked=exc.code
                    try: delay=int(exc.headers.get('Retry-After','0')) if exc.headers else 0
                    except (TypeError,ValueError):delay=0
                    cooldown=0 if blocked in (403,451) else min(3600,max(900 if blocked==418 else 120,delay))
    state['events']=state['events'][:100];state['completedAt']=clock()
    state['status']='restricted' if blocked in (403,451) else 'rate-limited' if blocked else 'partial' if state['errors'] else 'ok'
    return state,cooldown

def load_events(path):
    try:
        if path.stat().st_size>150000: return []
        data=json.loads(path.read_text(encoding='utf-8'))
        result=[]
        for e in data.get('events',[])[:100]:
            if (isinstance(e,dict) and re.fullmatch(r'[A-Z0-9]{1,30}USDT',e.get('symbol',''))
                and e.get('frame')=='1h' and isinstance(e.get('closedAt'),int)
                and e.get('direction') in ('up','down','flat') and math.isfinite(float(e['changePct']))
                and e.get('key')==e['symbol']+':'+str(e['closedAt'])):
                result.append({k:e[k] for k in ('key','symbol','frame','closedAt','direction','changePct')})
        return result
    except (OSError,ValueError,TypeError,KeyError,AttributeError): return []

def atomic_save(path,state):
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,delete=False) as f:
            tmp=Path(f.name);json.dump(state,f,ensure_ascii=False,allow_nan=False);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if tmp and tmp.exists():tmp.unlink()

class Monitor:
    def __init__(self,symbols,path):
        self.symbols=symbols;self.path=path;self.lock=threading.Lock()
        self.state=initial(symbols);self.state['events']=load_events(path)
        self.telegram_path=path.parent/'telegram-settings.json'
        self.alerts=Alerts(path.parent/'telegram-delivery.json')
        self.controls_path=path.parent/'telegram-controls.json'
        self.menu=Menu(self.controls_path,self.telegram_path,lambda:json.loads(self.get()))
        self.stop=threading.Event();self.failed=threading.Event()
    def get(self):
        with self.lock: return json.dumps(self.state,ensure_ascii=False,allow_nan=False).encode()
    def run_once(self):
        config=None;config_error=False
        try:config=load_config(self.telegram_path)
        except (OSError,ValueError,TypeError,KeyError,AttributeError):config_error=True
        control=defaults(config['profile'] if config else '')
        if config:
            try:control=read_controls(self.controls_path,config['profile'])
            except (ValueError,OSError,TypeError,AttributeError,KeyError):control['paused']=True;config_error=True
        state,delay=collect(config['symbols'] if config else self.symbols,self.state,signals=bool(config),mode=control['mode'])
        try:
            if config:
                newest=read_controls(self.controls_path,config['profile'])
                if newest['mode']!=control['mode']:control['paused']=True
                else:control['paused']=newest['paused']
            state['telegram']=self.alerts.process(state,config,milli_now,mode=control['mode'],paused=control['paused'])
        except (OSError,ValueError,TypeError,KeyError,TelegramError):
            # Never log Telegram URLs, credentials or a raw API response.
            state['telegram']={'status':'error','error':'Telegram notification unavailable'}
        if config_error:state['telegram']={'status':'error','error':'Invalid local Telegram settings'}
        state.pop('btcContext',None)
        try: atomic_save(self.path,state)
        except OSError:state['storageError']=True
        with self.lock:self.state=state
        return state,delay
    def run(self):
        last_status=None
        try:
            while not self.stop.is_set():
                state,delay=self.run_once()
                status=state['status']
                if status!=last_status or state.get('storageError'):
                    LOG.info('Market state=%s pairs=%d errors=%d storage_error=%s',status,len(state['pairs']),len(state['errors']),bool(state.get('storageError')))
                    last_status=status
                if status=='restricted':return  # no retry or alternate route
                if self.stop.wait(max(state.get('intervalSeconds',INTERVAL),delay)):return
        except Exception:
            LOG.exception('Unexpected monitor worker failure')
            self.failed.set()

def handler(monitor):
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(10)
            super().setup()
        def log_message(self,*args): pass
        def send(self,code,data=b'',kind='text/plain; charset=utf-8'):
            self.send_response(code)
            for k,v in SECURITY.items():self.send_header(k,v)
            self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(data)))
            self.end_headers()
            if self.command!='HEAD':self.wfile.write(data)
        def do_HEAD(self):self.do_GET()
        def do_GET(self):
            host=self.headers.get('Host')
            expected={'127.0.0.1:'+str(self.server.server_port),'localhost:'+str(self.server.server_port)}
            origin=self.headers.get('Origin')
            if host not in expected or (origin and origin!='http://'+host):
                return self.send(403,b'Forbidden')
            if self.path=='/api/local-monitor':
                return self.send(200,monitor.get(),'application/json; charset=utf-8')
            file=FILES.get(self.path)
            if file is None:return self.send(404,b'Not found')
            try:data=(ROOT/'web'/file).read_bytes()
            except OSError:return self.send(404,b'Not found')
            kind='text/html' if file.endswith('.html') else 'text/css' if file.endswith('.css') else 'application/javascript'
            return self.send(200,data,kind+'; charset=utf-8')
        def do_POST(self):self.send(405,b'Method not allowed')
        do_PUT=do_DELETE=do_PATCH=do_OPTIONS=do_POST
    return Handler

def configure_logging(directory):
    try:
        directory.mkdir(parents=True,exist_ok=True)
        handler=RotatingFileHandler(directory/'monitor.log',maxBytes=512000,backupCount=2,encoding='utf-8')
        handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
        LOG.addHandler(handler);LOG.setLevel(logging.INFO)
    except OSError:
        # The observer can still run; snapshot reports storage failures.
        LOG.addHandler(logging.NullHandler())

def main():
    parser=argparse.ArgumentParser(description='ALLRISE local monitor (loopback only)')
    parser.add_argument('--symbols',nargs='+',default=list(PAIRS))
    parser.add_argument('--port',type=int,default=8765)
    parser.add_argument('--once',action='store_true')
    parser.add_argument('--no-browser',action='store_true')
    args=parser.parse_args()
    symbols=list(dict.fromkeys(s.upper() for s in args.symbols))
    if not 1<=len(symbols)<=6 or any(not re.fullmatch(r'[A-Z0-9]{1,30}USDT',s) for s in symbols):parser.error('1–6 USDT symbols required')
    if not 1024<=args.port<=65535:parser.error('Port must be 1024–65535')
    state_dir=Path.home()/'.allrise-radar'
    configure_logging(state_dir)
    monitor=Monitor(symbols,state_dir/'monitor.json')
    if args.once:
        state,_=monitor.run_once();print(json.dumps({'status':state['status'],'pairs':len(state['pairs']),'errors':state['errors']},ensure_ascii=False))
        return 0 if state['status']=='ok' else 2
    try:
        server=ThreadingHTTPServer(('127.0.0.1',args.port),handler(monitor))
    except OSError:
        LOG.exception('Cannot bind local monitor port')
        return 1
    server.daemon_threads=True
    thread=threading.Thread(target=monitor.run,daemon=True);thread.start()
    menu_thread=threading.Thread(target=monitor.menu.run,daemon=True);menu_thread.start()
    url='http://127.0.0.1:'+str(args.port)+'/'
    LOG.info('Local observer started on loopback port %d',args.port)
    if sys.stdout is not None:print('ALLRISE: '+url+' | Ctrl+C to stop',flush=True)
    if not args.no_browser:webbrowser.open(url)
    # A dead worker must produce a non-zero process exit so Task Scheduler can
    # restart the task. A deliberate HTTP 403/451 stop is NOT a crash.
    server.timeout=1
    try:
        while not monitor.failed.is_set():
            server.handle_request()
            if not thread.is_alive() and monitor.state['status']!='restricted':
                monitor.failed.set()
        LOG.error('Monitor worker stopped unexpectedly; exiting for supervisor')
        return 1
    except KeyboardInterrupt:
        return 0
    except Exception:
        LOG.exception('Local server failure')
        return 1
    finally:
        monitor.stop.set();monitor.menu.stop.set();server.server_close()
        LOG.info('Local observer stopped')
if __name__=='__main__':raise SystemExit(main())
