"""Private, outbound-only Telegram bot notifications. No incoming trade commands.
Bot credentials stay under the user's home, encrypted with current-user DPAPI on Windows.
"""
import base64
import ctypes
from datetime import datetime, timezone, timedelta
import json
import os
from pathlib import Path
import re
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler
from signal_review import review, MODE_NAMES, FRAME_NAMES, HORIZONS

TOKEN_RE=re.compile(r'[0-9]{5,16}:[A-Za-z0-9_-]{25,100}')
SYMBOL_RE=re.compile(r'[A-Z0-9]{1,30}USDT')
PROFILE_RE=re.compile(r'[a-f0-9]{32}')
METHODS={'getMe','getUpdates','sendMessage'}
TZ=timezone(timedelta(hours=5))
DEFAULT_PAIRS=('BTCUSDT','ETHUSDT','SOLUSDT','BNBUSDT','XRPUSDT','DOGEUSDT')
class TelegramError(Exception):
    def __init__(self,code='network',retry=0):
        self.code=code;self.retry=retry
        super().__init__('Telegram: '+str(code))
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise TelegramError('redirect refused')

def call(token,method,data=None,timeout=10):
    if not TOKEN_RE.fullmatch(token) or method not in METHODS:raise TelegramError('invalid request')
    req=Request('https://api.telegram.org/bot'+token+'/'+method,
        data=json.dumps(data or {},ensure_ascii=False).encode('utf-8'),
        headers={'Content-Type':'application/json','Accept':'application/json'},method='POST')
    try:
        # Never follow a redirect or put the credential in process args/logs.
        with build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=timeout) as response:
            raw=response.read(1000001)
        if len(raw)>1000000:raise TelegramError('oversized response')
        obj=json.loads(raw)
        if not isinstance(obj,dict) or obj.get('ok') is not True:
            raise TelegramError('API rejected request')
        return obj.get('result')
    except HTTPError as exc:
        retry=0
        if exc.code==429:
            try:
                payload=json.loads(exc.read(4000));retry=int(payload.get('parameters',{}).get('retry_after',0))
            except (ValueError,TypeError,AttributeError):pass
        raise TelegramError(exc.code,max(0,min(retry,3600))) from None
    except TelegramError:raise
    except (OSError,ValueError,TypeError):raise TelegramError('network/invalid response') from None

def dpapi(data,protect):
    if os.name!='nt':return data
    from ctypes import wintypes
    class Blob(ctypes.Structure):
        _fields_=[('cbData',wintypes.DWORD),('pbData',ctypes.POINTER(ctypes.c_ubyte))]
    source=(ctypes.c_ubyte*len(data)).from_buffer_copy(data)
    inp=Blob(len(data),source);out=Blob()
    crypt=ctypes.WinDLL('crypt32',use_last_error=True)
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    # Current-user encryption, no prompts and no LocalMachine flag.
    func=crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    func.argtypes=[ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(Blob)]
    func.restype=wintypes.BOOL
    kernel.LocalFree.argtypes=[ctypes.c_void_p];kernel.LocalFree.restype=ctypes.c_void_p
    if not func(ctypes.byref(inp),None,None,None,None,1,ctypes.byref(out)):
        raise ValueError('Windows could not protect/unprotect Telegram credential')
    try:return ctypes.string_at(out.pbData,out.cbData)
    finally:kernel.LocalFree(ctypes.cast(out.pbData,ctypes.c_void_p))

def validate_symbols(symbols):
    if not isinstance(symbols,(tuple,list)) or not 1<=len(symbols)<=6 or len(set(symbols))!=len(symbols) or any(not isinstance(s,str) or not SYMBOL_RE.fullmatch(s) for s in symbols):
        raise ValueError('1–6 different USDT contracts required')
    return list(symbols)

def private_save(path,data):
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    if path.is_symlink() or path.parent.is_symlink():raise ValueError('Unexpected settings path')
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,delete=False) as file:
            tmp=Path(file.name)
            if os.name!='nt':os.chmod(tmp,0o600)
            json.dump(data,file,ensure_ascii=False,allow_nan=False)
            file.flush();os.fsync(file.fileno())
        os.replace(tmp,path)
    finally:
        if tmp is not None:tmp.unlink(missing_ok=True)

def read_private(path,max_size=40000):
    if path.is_symlink() or path.parent.is_symlink() or path.stat().st_size>max_size:raise ValueError('Invalid settings file')
    if os.name!='nt' and path.stat().st_mode&0o077:raise ValueError('Settings permissions must be private')
    with path.open(encoding='utf-8') as f:return json.load(f)

def save_config(path,token,chat,symbols,profile):
    if not TOKEN_RE.fullmatch(token) or type(chat) is not int or chat<=0 or not PROFILE_RE.fullmatch(profile):raise ValueError('Invalid pairing')
    raw=token.encode('ascii')
    private_save(path,{'version':1,'credential':base64.b64encode(dpapi(raw,True)).decode('ascii'),
        'protection':'dpapi-user' if os.name=='nt' else 'local-file-0600','chat':chat,'symbols':validate_symbols(symbols),'profile':profile})

def load_config(path):
    if not path.exists() and not path.is_symlink():return None
    data=read_private(path)
    if (not isinstance(data,dict) or data.get('version')!=1 or data.get('protection')!=('dpapi-user' if os.name=='nt' else 'local-file-0600')
        or not isinstance(data.get('profile'),str) or not PROFILE_RE.fullmatch(data['profile'])
        or type(data.get('chat')) is not int or data['chat']<=0):raise ValueError('Invalid Telegram configuration')
    token=dpapi(base64.b64decode(data['credential'],validate=True),False).decode('ascii')
    if not TOKEN_RE.fullmatch(token):raise ValueError('Invalid bot credential')
    return {'token':token,'chat':data['chat'],'symbols':validate_symbols(data['symbols']),'profile':data['profile']}

def at(ms):return datetime.fromtimestamp(ms/1000,TZ).strftime('%d.%m %H:%M:%S')
def fmt(x):return format(x,'.8g')
def signal_message(symbol,r,now):
    mode=r.get('mode','short')
    horizon=HORIZONS.get(mode,HORIZONS['short'])
    # The horizon is a monitoring style, not a forecast. The next bar is a
    # hard revalidation deadline; never imply a profitable holding duration.
    return (('🟢' if r['state']=='LONG' else '🔴')+f" {symbol} · {r['state']} · {MODE_NAMES[mode]}\n"
        f"Условия совпали — можно рассмотреть сценарий.\n"
        f"Цена: {fmt(r['price'])} USDT | зона: {fmt(r['zoneLow'])}–{fmt(r['zoneHigh'])}\n"
        f"Условный SL: {fmt(r['stop'])} | TP 2R: {fmt(r['target'])}\n"
        f"Ориентир наблюдения: {horizon}. Перепроверить до {at(r['reviewUntil'])} UTC+5 (следующая {FRAME_NAMES.get(r.get('fastFrame'),'5м')} свеча).\n"
        + ('⚠ '+' '.join(r.get('warnings',[]))+'\n' if r.get('warnings') else '')
        + 'Не прогноз удержания. Уровни примерные, без комиссий и проскальзывания. При потере подтверждения — WAIT.')

class Alerts:
    def __init__(self,path,sender=call):
        self.path=path;self.sender=sender;self.profile=None;self.attempted=[];self.active={};self.last_sent=None
        self.next_send=0;self.disabled=False;self.error=None
    def select(self,config):
        if config and self.profile==config['profile']:return
        self.profile=config['profile'] if config else None
        self.attempted=[];self.active={};self.last_sent=None;self.next_send=0;self.disabled=False;self.error=None
        if not config:return
        try:
            data=read_private(self.path,70000)
            if data.get('profile')!=self.profile:return
            self.attempted=[x for x in data.get('attempted',[])[:200] if isinstance(x,str) and len(x)<160]
            self.active={s:a for s,a in data.get('active',{}).items() if (SYMBOL_RE.fullmatch(s) or (':' in s and s.split(':',1)[0] in MODE_NAMES and SYMBOL_RE.fullmatch(s.split(':',1)[1]))) and isinstance(a,dict) and a.get('state') in ('LONG','SHORT') and type(a.get('closedAt')) is int}
            self.last_sent=data.get('lastSent') if type(data.get('lastSent')) is int else None
        except (OSError,ValueError,TypeError,AttributeError):pass
    def persist(self):
        private_save(self.path,{'profile':self.profile,'attempted':self.attempted[:200],'active':self.active,'lastSent':self.last_sent})
    def send(self,config,key,text,now,state_change):
        if self.disabled or now<self.next_send or key in self.attempted:return False
        # Persist the attempt and state transition before sending; on ambiguous
        # timeout do not blindly resend the same alert. Telegram has no sendMessage idempotency key.
        old_active=dict(self.active)
        old_attempted=list(self.attempted)
        self.attempted.insert(0,key);state_change()
        try:self.persist()
        except (OSError,ValueError):
            self.attempted=old_attempted;self.active=old_active;self.error='local storage unavailable';return False
        try:
            self.sender(config['token'],'sendMessage',{'chat_id':config['chat'],'text':text,'link_preview_options':{'is_disabled':True},**({'reply_markup':{'inline_keyboard':[[{'text':'Открыть Binance · график','url':'https://www.binance.com/en-KZ/futures/'+key.split(':')[1]}]]}} if re.fullmatch(r'(scalp|short|intraday):[A-Z0-9]{1,30}USDT:[0-9]+:(LONG|SHORT)',key) else {})})
            self.last_sent=now;self.error=None
            try:self.persist()
            except (OSError,ValueError):self.error='local storage unavailable'
            return True
        except TelegramError as exc:
            self.error='HTTP '+str(exc.code) if isinstance(exc.code,int) else str(exc.code)
            if exc.code in (401,403):self.disabled=True
            # Only a definite rate-limit rejection is eligible for retry, and
            # the caller must independently revalidate the scenario next cycle.
            if exc.code==429:
                self.next_send=now+1000*max(5,exc.retry)
                self.attempted=old_attempted;self.active=old_active
                try:self.persist()
                except (OSError,ValueError):self.error='local storage unavailable';self.disabled=True
            else:self.next_send=now+60000
            return False
    def process(self,state,config,clock,mode='short',paused=False):
        self.select(config)
        if not config:return {'status':'not-configured'}
        pairs={p['symbol']:p for p in state.get('pairs',[])}
        btc=state.get('btcContext')
        blocked=state.get('status') in ('restricted','rate-limited')
        summaries={}
        for symbol in config['symbols']:
            now=clock()
            p=pairs.get(symbol,{'symbol':symbol})
            r=review(p,btc,now,blocked,mode=mode)
            summaries[symbol]={'state':r['state'],'reason':r['reason'],'reviewUntil':r.get('reviewUntil'),**{k:r[k] for k in ('price','stop','target','zoneLow','zoneHigh','riskPct','warnings','fastFrame','mode') if k in r}}
            slot=mode+':'+symbol
            old=self.active.get(slot) or (self.active.get(symbol) if mode=='short' else None)
            if paused:continue
            if r['state'] in ('LONG','SHORT'):
                if r['reviewUntil']-now<=10000:continue  # do not send a nearly expired scenario
                key=f"{mode}:{symbol}:{r['closedAt']}:{r['state']}"
                if old and old['state']==r['state'] and old['closedAt']==r['closedAt']:continue
                if mode=='short' and f"{symbol}:{r['closedAt']}:{r['state']}" in self.attempted:continue
                self.send(config,key,signal_message(symbol,r,now),now,lambda:self.active.update({slot:{'state':r['state'],'closedAt':r['closedAt']}}))
            elif old:
                # Data unavailable is not evidence of a reversal; distinguish it.
                key=f"{mode}:{symbol}:{old['closedAt']}:{old['state']}:WAIT"
                label='Условия больше не подтверждены.' if r['available'] else 'Свежая проверка недоступна.'
                message=f"🟡 ALLRISE · {symbol} · WAIT\nПрежний {old['state']}: {label}\n{r['reason']}\nНа {at(now)} (UTC+5). Это не команда закрыть/открыть сделку."
                self.send(config,key,message,now,lambda:(self.active.pop(slot,None),self.active.pop(symbol,None)))
        return {'status':'error' if self.error else 'ready','lastSent':self.last_sent,'error':self.error,'scenarios':summaries,'mode':mode,'paused':paused}
