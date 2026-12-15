"""Private Telegram analysis controls; public market data only.
No Binance account access, trade permissions, execution, or credentials.
"""
import time
import threading
from signal_review import MODE_NAMES, MODES
from telegram_alerts import call, TelegramError, private_save, read_private, load_config, save_config, validate_symbols, at, signal_message

BUTTONS={
    '⚡ Скальпинг':'scalp','⏱ Краткосрочный':'short','📊 Внутридневной':'intraday',
    '📍 Монеты':'coins','📈 Анализ':'status','📈 Статус':'status',
    '⏸ Пауза сигналов':'pause','▶ Сигналы вкл.':'resume','📋 Меню':'status'
}
KEYBOARD={'keyboard':[[{'text':s} for s in row] for row in [
    ('⚡ Скальпинг','⏱ Краткосрочный','📊 Внутридневной'),
    ('📍 Монеты','📈 Анализ'),
    ('⏸ Пауза сигналов','▶ Сигналы вкл.'),
    ('📋 Меню',)]],'resize_keyboard':True,'is_persistent':True}

def defaults(profile):
    return {'profile':profile,'mode':'scalp','paused':False,'offset':None}

def read_controls(path,profile):
    if not path.exists() and not path.is_symlink():return defaults(profile)
    d=read_private(path)
    if not isinstance(d,dict) or d.get('profile')!=profile:return defaults(profile)
    if d.get('mode') not in MODES or type(d.get('paused')) is not bool:raise ValueError('Invalid controls')
    offset=d.get('offset')
    if offset is not None and (type(offset) is not int or offset<0):raise ValueError('Invalid update offset')
    return {k:d[k] for k in defaults(profile)}

def authorize(update,chat,now):
    if not isinstance(update,dict):return None
    msg=update.get('message') or {};ch=msg.get('chat') or {};sender=msg.get('from') or {}
    if (ch.get('type')!='private' or ch.get('id')!=chat or sender.get('id')!=chat or sender.get('is_bot') is not False
            or type(msg.get('date')) is not int or not -5<=now-msg['date']<=120):return None
    text=msg.get('text')
    if text in ('/start','/menu','/status','/analysis'):return 'status'
    if isinstance(text,str) and text.startswith('/coins '):
        try:
            symbols=validate_symbols([x if x.endswith('USDT') else x+'USDT' for x in text[7:].upper().replace(',',' ').split()])
            return 'coins:'+','.join(symbols)
        except (ValueError,TypeError):return 'coins-invalid'
    return BUTTONS.get(text) if isinstance(text,str) else None

def snapshot_status(state,controls,config,now):
    latest=state.get('completedAt');now_ms=now*1000
    fresh=type(latest) is int and -1000<=now_ms-latest<=(20000 if controls['mode']=='scalp' else 45000) and state.get('status') in ('ok','partial')
    t=state.get('telegram') or {}
    scenarios=t.get('scenarios') if fresh and t.get('mode')==controls['mode'] else None
    lines=['ALLRISE · '+MODE_NAMES[controls['mode']],
           'Сигналы: '+('на паузе' if controls['paused'] else 'включены')]
    for symbol in config['symbols']:
        s=(scenarios or {}).get(symbol,{})
        label=s.get('state','WAIT')
        if label in ('LONG','SHORT') and isinstance(s.get('reviewUntil'),int) and s['reviewUntil']>now_ms and all(k in s for k in ('price','stop','target','zoneLow','zoneHigh','riskPct','warnings','fastFrame','mode')):
            lines.append(signal_message(symbol,s,now_ms))
        elif label=='WAIT' and s:
            lines.append('🟡 '+symbol+' · WAIT\n'+s.get('reason','Нет подтверждения.'))
        else:
            lines.append('🟡 '+symbol+' · WAIT — ожидаю свежую проверку выбранного режима.')
    return '\n\n'.join(lines)[:3900]

def handle(action,controls,state,config,now):
    if action in MODES:
        controls['mode']=action
        return 'Выбран режим: '+MODE_NAMES[action]+'. Сценарии обновятся на следующей проверке. Прежний режим больше не отслеживается.'
    if action=='pause':
        controls['paused']=True
        return 'Сигналы Telegram приостановлены. Анализ по кнопке доступен.'
    if action=='resume':
        controls['paused']=False
        return 'Сигналы Telegram включены. Сделки ты открываешь и закрываешь сам.'
    if action=='coins':
        return 'Монеты для наблюдения:\n'+'\n'.join(config['symbols'])+'\nЧтобы изменить список, отправь /coins EDENUSDT TAIKOUSDT (1–6 символов).'
    if action=='coins-invalid':return 'Укажи от 1 до 6 разных USDT-контрактов: /coins EDENUSDT TAIKOUSDT.'
    return snapshot_status(state,controls,config,now)

class Menu:
    def __init__(self,path,config_path,snapshot,sender=call):
        self.path=path;self.config_path=config_path;self.snapshot=snapshot;self.sender=sender
        self.stop=threading.Event()
    def poll(self,config,now=None):
        c=read_controls(self.path,config['profile'])
        args={'timeout':10,'limit':30,'allowed_updates':['message']}
        if c['offset'] is not None:args['offset']=c['offset']
        updates=self.sender(config['token'],'getUpdates',args,timeout=15)
        if not isinstance(updates,list):return
        stamp=int(time.time()) if now is None else now
        for u in updates:
            if not isinstance(u,dict) or type(u.get('update_id')) is not int:continue
            uid=u['update_id']
            if c['offset'] is not None and uid<c['offset']:continue
            c['offset']=uid+1
            action=authorize(u,config['chat'],stamp)
            if action and action.startswith('coins:'):
                latest=load_config(self.config_path)
                if latest and latest['profile']==config['profile'] and latest['chat']==config['chat']:
                    latest['symbols']=validate_symbols(action[6:].split(','))
                    save_config(self.config_path,**latest);config=latest
                    answer='Список наблюдения обновлён: '+', '.join(latest['symbols'])+'. Применится на следующей проверке.'
                else:answer='Настройка бота изменилась. Повтори после проверки привязки.'
            elif action:answer=handle(action,c,self.snapshot(),config,stamp)
            else:answer=None
            private_save(self.path,c)
            if answer:
                self.sender(config['token'],'sendMessage',{'chat_id':config['chat'],'text':answer,'reply_markup':KEYBOARD})
    def run(self):
        while not self.stop.is_set():
            delay=1
            try:
                config=load_config(self.config_path)
                if config:self.poll(config)
            except TelegramError as exc:
                delay=max(30,exc.retry) if exc.code==429 else 30
            except (ValueError,OSError,TypeError,KeyError,AttributeError):delay=30
            self.stop.wait(delay)
