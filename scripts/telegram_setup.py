"""Interactive, local-only setup. Run from TELEGRAM-WINDOWS.cmd."""
import getpass
import secrets
import re
import sys
import time
from pathlib import Path
from telegram_alerts import (TOKEN_RE, DEFAULT_PAIRS, TelegramError, call, load_config, save_config, validate_symbols)

PATH=Path.home()/'.allrise-radar'/'telegram-settings.json'

def get_symbols(default):
    print('Монеты для фонового наблюдения (1–6). Например: EDENUSDT BTCUSDT ETHUSDT.')
    raw=input('Через пробел [Enter: '+ ' '.join(default)+']: ').strip().upper()
    if not raw:return list(default)
    values=[x if x.endswith('USDT') else x+'USDT' for x in raw.replace(',',' ').split()]
    return validate_symbols(values)

def match_pair(updates,code,started):
    """Accept only the fresh, exact private-chat challenge from a real user."""
    for update in updates:
        if not isinstance(update,dict):continue
        msg=update.get('message') or {};chat=msg.get('chat') or {};sender=msg.get('from') or {}
        if (msg.get('text')=='/start '+code and chat.get('type')=='private'
                and type(chat.get('id')) is int and chat['id']>0 and sender.get('id')==chat['id']
                and sender.get('is_bot') is False and type(msg.get('date')) is int and msg['date']>=started-5):
            return chat['id']
    return None

def pair(token,clock=time.time,request=call):
    bot=request(token,'getMe')
    if not isinstance(bot,dict) or bot.get('is_bot') is not True or not isinstance(bot.get('username'),str) or not re.fullmatch(r'[A-Za-z0-9_]{5,32}',bot['username']):
        raise ValueError('Некорректное имя бота.')
    code=secrets.token_urlsafe(18);started=int(clock());deadline=started+180
    print('Открой ссылку в Telegram (тот аккаунт, который должен получать уведомления):')
    print('https://t.me/'+bot['username']+'?start='+code)
    print('Нажми Start. Если ссылка не сработала, отправь боту команду:')
    print('/start '+code)
    print('Ожидаю подтверждение до 3 минут...')
    offset=None
    while clock()<deadline:
        args={'timeout':10,'allowed_updates':['message']}
        if offset is not None:args['offset']=offset
        updates=request(token,'getUpdates',args,timeout=15)
        if not isinstance(updates,list):raise TelegramError('invalid pairing response')
        found=match_pair(updates,code,started)
        if found:return found
        ids=[x.get('update_id') for x in updates if isinstance(x,dict) and type(x.get('update_id')) is int]
        if ids:offset=max(ids)+1
    raise ValueError('Время подключения истекло. Запусти настройку заново.')

def test(config):
    from telegram_menu import KEYBOARD
    call(config['token'],'sendMessage',{'chat_id':config['chat'],'text':'✅ ALLRISE: тест Telegram-уведомлений. Монеты: '+', '.join(config['symbols'])+'. Реальные сценарии появятся только при выполнении всех фильтров.','reply_markup':KEYBOARD})

def main():
    if not sys.stdin.isatty():raise ValueError('Открой настройку в обычном локальном терминале.')
    try:config=load_config(PATH)
    except (ValueError,OSError,TypeError,KeyError,AttributeError):config=None;print('Старую настройку не удалось прочитать. Можно заново подключить своего бота.')
    print('ALLRISE · Telegram (локальная настройка)')
    print('1 — Подключить нового бота\n2 — Изменить список монет\n3 — Тестовое уведомление\n4 — Отключить уведомления')
    action=input('Выбор [1]: ').strip() or '1'
    if action=='1':
        print('Создай отдельного бота через https://t.me/BotFather → /newbot. Токен не отправляй никому.')
        if config:
            print('Перед повторной привязкой останови монитор (STOP-WINDOWS.cmd), чтобы он не получал команды одновременно с настройкой.')
        # getpass can fall back to visible input on unsupported terminals; fail closed.
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter('error',getpass.GetPassWarning)
            token=getpass.getpass('Вставь токен бота (ввод скрыт): ').strip()
        if not TOKEN_RE.fullmatch(token):raise ValueError('Неверный формат токена.')
        symbols=get_symbols(config['symbols'] if config else ['EDENUSDT','BTCUSDT'])
        chat=pair(token)
        config={'token':token,'chat':chat,'symbols':symbols,'profile':secrets.token_hex(16)}
        test(config)
        save_config(PATH,**config)
        print('Подключено, тестовое сообщение отправлено. Монитор подхватит настройку в следующем цикле.')
    elif action=='2' and config:
        config['symbols']=get_symbols(config['symbols'])
        save_config(PATH,**config)
        print('Список сохранён; новый список применяется в следующем цикле.')
    elif action=='3' and config:
        test(config);print('Тестовое сообщение отправлено.')
    elif action=='4':
        if input('Отключить Telegram-уведомления? Введи YES: ')=='YES':
            PATH.unlink(missing_ok=True);print('Отключено. Binance-монитор продолжает работать.')
    else:print('Сначала подключи бота либо выбери допустимый пункт.')
    return 0

if __name__=='__main__':
    try:raise SystemExit(main())
    except (ValueError,OSError,TelegramError,KeyboardInterrupt,EOFError,getpass.GetPassWarning):
        # Do not display exception details: some network exceptions can contain the bot URL/token.
        print('Не удалось завершить настройку. Проверь токен, доступ к Telegram и повтори. Токен не был опубликован.',file=sys.stderr)
        raise SystemExit(1)
