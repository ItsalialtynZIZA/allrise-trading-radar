import json
import os
from pathlib import Path
import tempfile
import time
import unittest
import sys
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import signal_review as sr
import telegram_menu as menu
import telegram_alerts as ta
import local_monitor as lm
from test_telegram_alerts import NOW, TOKEN, CHAT, PROFILE, bar, pair, config

def update(text,chat=CHAT,sender=CHAT,kind='private',stamp=NOW//1000,uid=1):
    return {'update_id':uid,'message':{'text':text,'date':stamp,'chat':{'type':kind,'id':chat},'from':{'id':sender,'is_bot':False}}}

class MenuTests(unittest.TestCase):
    def test_three_modes_and_wait_on_malformed_data(self):
        for mode,(slow,mid,fast) in sr.MODES.items():
            p=pair();p['frames']={tf:bar(tf) for tf in (slow,mid,fast)}
            b=bar(mid)
            r=sr.review(p,b,NOW,mode=mode)
            self.assertEqual(r['state'],'LONG')
            self.assertEqual(r['fastFrame'],fast)
            self.assertLessEqual(r['reviewUntil']-NOW,sr.STEPS[fast])
            p['frames'][fast]['vol']=.1
            self.assertEqual(sr.review(p,b,NOW,mode=mode)['state'],'WAIT')
    def test_owner_commands_only(self):
        now=NOW//1000
        self.assertEqual(menu.authorize(update('⚡ Скальпинг'),CHAT,now),'scalp')
        self.assertEqual(menu.authorize(update('/coins eden taikousdt'),CHAT,now),'coins:EDENUSDT,TAIKOUSDT')
        self.assertEqual(menu.authorize(update('/coins BTC BTC'),CHAT,now),'coins-invalid')
        for u in (update('⚡ Скальпинг',chat=1),update('🛑 Стоп торговли',sender=1),update('📈 Статус',kind='group'),update('▶ Сигналы вкл.',stamp=now-121),update('/trade BTCUSDT')):
            self.assertIsNone(menu.authorize(u,CHAT,now))
    def test_menu_persistence_pause_and_owner_only(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);calls=[]
            messages=[update('⚡ Скальпинг',uid=1),update('⏸ Пауза сигналов',uid=2),update('▶ Сигналы вкл.',uid=3),update('📈 Статус',chat=999,uid=4)]
            def request(token,method,data,**kwargs):
                if method=='getUpdates':return messages
                calls.append(data);return {'message_id':1}
            m=menu.Menu(root/'controls.json',root/'config.json',lambda:{},request)
            m.poll(config(),NOW//1000)
            c=menu.read_controls(root/'controls.json',PROFILE)
            self.assertEqual(c['mode'],'scalp')
            self.assertFalse(c['paused']);self.assertNotIn('halted',c)
            self.assertEqual(c['offset'],5)
            self.assertEqual(len(calls),3)
            self.assertEqual(calls[0]['reply_markup'],menu.KEYBOARD)
            m.poll(config(),NOW//1000);self.assertEqual(len(calls),3)
    def test_owner_can_change_symbols_but_no_account_or_trade_commands(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);calls=[]
            ta.save_config(root/'config.json',**config())
            updates=[update('/coins TAIKO EDEN',uid=1),update('/coins BTC',sender=9,uid=2),update('/trade BTCUSDT',uid=3)]
            def request(token,method,data,**kwargs):
                if method=='getUpdates':return updates
                calls.append(data);return {'message_id':1}
            m=menu.Menu(root/'controls.json',root/'config.json',lambda:{},request)
            m.poll(config(),NOW//1000)
            self.assertEqual(ta.load_config(root/'config.json')['symbols'],['TAIKOUSDT','EDENUSDT'])
            self.assertEqual(len(calls),1)
            self.assertNotIn('Реальный счёт',json.dumps(menu.KEYBOARD,ensure_ascii=False))
    def test_status_rejects_expired_signal(self):
        c=menu.defaults(PROFILE)
        s={'status':'ok','completedAt':NOW,'telegram':{'mode':'scalp','scenarios':{'EDENUSDT':{'state':'LONG','reviewUntil':NOW-1}}}}
        self.assertIn('WAIT',menu.snapshot_status(s,c,config(),NOW//1000+1))
    def test_alert_message_contains_horizon_and_recheck(self):
        p=pair();p['frames']={tf:bar(tf) for tf in ('1m','5m','15m')}
        r=sr.review(p,bar('5m'),NOW,mode='scalp')
        self.assertEqual(r['state'],'LONG')
        message=ta.signal_message('EDENUSDT',r,NOW)
        self.assertIn('1–5 минут',message);self.assertIn('Перепроверить',message);self.assertIn('условный sl',message.lower())
        self.assertIn('Не прогноз удержания',message)
    def test_scalp_pause_blocks_sending(self):
        p=pair();p['frames']={tf:bar(tf) for tf in ('1m','5m','15m')}
        with tempfile.TemporaryDirectory() as d:
            calls=[]
            a=ta.Alerts(Path(d)/'alerts.json',lambda *args:calls.append(args))
            # choose a timestamp within active candle, not near expiration
            now=NOW
            s={'status':'ok','pairs':[p],'btcContext':bar('5m')}
            a.process(s,config(),lambda:now,mode='scalp',paused=True)
            self.assertEqual(calls,[])
            a.process(s,config(),lambda:now,mode='scalp')
            if sr.review(p,bar('5m'),now,mode='scalp')['reviewUntil']-now>10000:
                self.assertEqual(len(calls),1)
                self.assertIn('Открыть Binance',json.dumps(calls[0][2]['reply_markup'],ensure_ascii=False))
    def test_mode_collection_gets_btc_mid_frame(self):
        frames=[]
        def req(path,params):
            if path.endswith('24hr'):return {'symbol':params['symbol'],'lastPrice':'200','priceChangePercent':'5','closeTime':NOW}
            if path.endswith('premiumIndex'):return {'symbol':params['symbol'],'lastFundingRate':'0'}
            frames.append((params['symbol'],params['interval']))
            step=sr.STEPS[params['interval']];end=NOW//step*step
            return [[end-step*(180-i),100+i,101+i,99+i,100+i,1,end-step*(179-i)-1] for i in range(180)]
        s,_=lm.collect(['EDENUSDT'],lm.initial(['EDENUSDT']),req,lambda:NOW,signals=True,mode='scalp')
        self.assertIn(('EDENUSDT','1m'),frames);self.assertIn(('BTCUSDT','5m'),frames)
        self.assertEqual(s['status'],'ok')

if __name__=='__main__':unittest.main()
