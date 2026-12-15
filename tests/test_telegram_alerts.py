import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import local_monitor as m
import signal_review as sr
import telegram_alerts as tg
import telegram_setup as setup

NOW=1700000123000
TOKEN='123456:'+('x'*30)
PROFILE='a'*32
CHAT=12345

def bar(tf,side='up',overrides=None):
    up=side=='up'
    return {'direction':side,'closedAt':NOW//sr.STEPS[tf]*sr.STEPS[tf]-1,'close':101 if up else 99,
        'open':100,'r':50,'vol':2,'atr':2,'support':99.5,'resistance':100.5,**(overrides or {})}

def pair(side='up',symbol='EDENUSDT'):
    return {'symbol':symbol,'ticker':{'price':101 if side=='up' else 99,'at':NOW},
            'frames':{tf:bar(tf,side) for tf in ('1h','15m','5m','1d')},'funding':-.003}

def state(side='up'):
    return {'status':'ok','pairs':[pair(side)],'btcContext':bar('15m',side)}

def config(symbols=None):
    return {'token':TOKEN,'chat':CHAT,'symbols':symbols or ['EDENUSDT'],'profile':PROFILE}

class ReviewTests(unittest.TestCase):
    def test_long_short_levels_and_deadline(self):
        for side in ('up','down'):
            p=pair(side);r=sr.review(p,bar('15m',side),NOW)
            self.assertEqual(r['state'],'LONG' if side=='up' else 'SHORT')
            self.assertAlmostEqual(abs(r['target']-r['price']),2*abs(r['stop']-r['price']))
            self.assertGreater(r['reviewUntil'],NOW)
            self.assertLessEqual(r['reviewUntil']-NOW,300000)
            self.assertIn('funding',r['warnings'][0])
            message=tg.signal_message('EDENUSDT',r,NOW)
            self.assertIn('Перепроверить',message)
            self.assertNotIn(TOKEN,message)
    def test_wait_for_conflict_stale_or_no_breakout(self):
        for mutate in (
            lambda p:p['frames']['15m'].update(direction='down'),
            lambda p:p['frames']['5m'].update(vol=1.49),
            lambda p:p['frames']['15m'].update(vol=.79),
            lambda p:p['frames']['5m'].update(r=70),
            lambda p:p['frames']['15m'].update(r=70),
            lambda p:p['frames']['5m'].update(close=100.5),
            lambda p:p['ticker'].update(price=100.5),
            lambda p:p['ticker'].update(price=103),
            lambda p:p['ticker'].update(at=NOW-45001),
            lambda p:p['frames']['1h'].update(closedAt=NOW-3600000),
        ):
            p=pair();mutate(p);r=sr.review(p,bar('15m'),NOW)
            self.assertEqual(r['state'],'WAIT');self.assertNotIn('stop',r)
        self.assertEqual(sr.review(pair(),bar('15m','down'),NOW)['state'],'WAIT')
        self.assertEqual(sr.review(pair(),None,NOW)['state'],'WAIT')
        self.assertEqual(sr.review(pair(),bar('15m'),NOW,True)['state'],'WAIT')
        self.assertEqual(sr.review(pair(symbol='BTCUSDT'),None,NOW)['state'],'LONG')
    def test_python_js_review_equivalent(self):
        cases=[]
        for side in ('up','down'):
            for mode in ('valid','volume','stale','btc','late','rsi'):
                p=pair(side);btc=bar('15m',side)
                if mode=='volume':p['frames']['5m']['vol']=.3
                if mode=='stale':p['frames']['1h']['closedAt']-=3600000
                if mode=='btc':btc=bar('15m','down' if side=='up' else 'up')
                if mode=='late':p['ticker']['price']=105 if side=='up' else 95
                if mode=='rsi':p['frames']['15m']['r']=80 if side=='up' else 20
                def to_js(b):return {**b,'last':{'end':b['closedAt'],'c':b['close'],'o':b['open']}}
                js={'frames':{tf:to_js(b) for tf,b in p['frames'].items()},'btc':to_js(btc),'price':p['ticker']['price'],'now':NOW,'updated':NOW,'funding':p['funding']}
                cases.append((sr.review(p,btc,NOW),js))
        try:
            out=subprocess.run(['node','-e',"const {multiFrame}=require('./web/advisor.js');let a=JSON.parse(require('fs').readFileSync(0,'utf8'));console.log(JSON.stringify(a.map(multiFrame)))"],
                input=json.dumps([j for _,j in cases]),text=True,capture_output=True,cwd=Path(__file__).resolve().parents[1],check=True,timeout=10)
        except FileNotFoundError:self.skipTest('Node not installed')
        for (py,_),js in zip(cases,json.loads(out.stdout)):
            self.assertEqual(py['state'].lower(),js['state'])
            if py['state']!='WAIT':
                self.assertAlmostEqual(py['stop'],js['levels']['stop'])
                self.assertAlmostEqual(py['target'],js['levels']['target'])

class TelegramTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'delivery.json'
        self.calls=[]
    def sender(self,token,method,data):
        self.assertEqual(token,TOKEN);self.assertEqual(method,'sendMessage')
        self.assertEqual(data['chat_id'],CHAT);self.calls.append(data['text'])
        return {'message_id':1}
    def test_deduplicates_on_restart_and_reports_wait(self):
        a=tg.Alerts(self.path,self.sender)
        r=a.process(state(),config(),lambda:NOW)
        self.assertEqual(r['status'],'ready');self.assertEqual(r['scenarios']['EDENUSDT']['state'],'LONG')
        self.assertEqual(len(self.calls),1)
        a=tg.Alerts(self.path,self.sender)
        a.process(state(),config(),lambda:NOW)
        self.assertEqual(len(self.calls),1)
        s=state();s['pairs'][0]['ticker']['price']=100
        a.process(s,config(),lambda:NOW)
        self.assertEqual(len(self.calls),2);self.assertIn('WAIT',self.calls[-1])
        tg.Alerts(self.path,self.sender).process(s,config(),lambda:NOW)
        self.assertEqual(len(self.calls),2)
    def test_no_send_wait_without_prior_alert_and_unavailable_not_reversal(self):
        s=state();s['status']='restricted'
        a=tg.Alerts(self.path,self.sender);a.process(s,config(),lambda:NOW)
        self.assertEqual(self.calls,[])
        a.process(state(),config(),lambda:NOW)
        a.process(s,config(),lambda:NOW)
        self.assertIn('Свежая проверка недоступна',self.calls[-1])
    def test_rate_limit_retry_after_revalidate(self):
        def fail_once(*args):
            if not self.calls:
                self.calls.append('429');raise tg.TelegramError(429,30)
            return self.sender(*args)
        a=tg.Alerts(self.path,fail_once)
        self.assertEqual(a.process(state(),config(),lambda:NOW)['status'],'error')
        a.process(state(),config(),lambda:NOW+10000);self.assertEqual(len(self.calls),1)
        a.process(state(),config(),lambda:NOW+30000);self.assertEqual(len(self.calls),2)
    def test_ambiguous_timeout_does_not_repeat_same_message(self):
        def timeout(*args):self.calls.append('timeout');raise tg.TelegramError('network')
        a=tg.Alerts(self.path,timeout);a.process(state(),config(),lambda:NOW)
        a=tg.Alerts(self.path,self.sender);a.process(state(),config(),lambda:NOW)
        self.assertEqual(self.calls,['timeout'])
    def test_config_roundtrip_protection_and_selection(self):
        path=Path(self.tmp.name)/'settings.json'
        tg.save_config(path,**config())
        self.assertEqual(tg.load_config(path),config())
        self.assertNotIn(TOKEN,path.read_text())
        if os.name=='nt':
            data=json.loads(path.read_text());self.assertEqual(data['protection'],'dpapi-user')
            import base64
            self.assertNotEqual(base64.b64decode(data['credential']),TOKEN.encode())
        else:self.assertEqual(path.stat().st_mode&0o777,0o600)
        with self.assertRaises(ValueError):tg.validate_symbols(['BTCUSDT','BTCUSDT'])
        with self.assertRaises(ValueError):tg.validate_symbols(['https://example.com'])
    def test_pairing_exact_private_code(self):
        msg={'message':{'text':'/start abc','date':NOW//1000,'chat':{'type':'private','id':CHAT},'from':{'id':CHAT,'is_bot':False}}}
        self.assertEqual(setup.match_pair([msg],'abc',NOW//1000),CHAT)
        self.assertIsNone(setup.match_pair([msg],'different',NOW//1000))
        msg['message']['chat']['type']='group'
        self.assertIsNone(setup.match_pair([msg],'abc',NOW//1000))
    def test_local_collection_extra_btc_and_frames_and_restriction(self):
        calls=[]
        def request(path,params):
            calls.append((path,params.copy()))
            if path.endswith('24hr'):return {'symbol':params['symbol'],'lastPrice':'200','priceChangePercent':'5','closeTime':NOW}
            if path.endswith('premiumIndex'):return {'symbol':params['symbol'],'lastFundingRate':'0.001'}
            step=m.FRAMES[params['interval']];end=NOW//step*step
            return [[end-step*(180-i),100+i,101+i,99+i,100+i,1,end-step*(179-i)-1] for i in range(180)]
        s,_=m.collect(['EDENUSDT'],m.initial(['EDENUSDT']),request,lambda:NOW,signals=True)
        self.assertEqual(s['status'],'ok');self.assertEqual(s['intervalSeconds'],15)
        self.assertEqual(set(s['pairs'][0]['frames']),{'5m','15m','1h','4h','1d'})
        self.assertEqual(s['btcContext']['direction'],'up')
        self.assertEqual(sum(x[1]['symbol']=='BTCUSDT' for x in calls),1)
        self.assertEqual(s['pairs'][0]['funding'],.001)
        calls.clear()
        def blocked(path,params):
            calls.append(path);raise HTTPError('https://fapi.binance.com',451,'restricted',{},None)
        s,_=m.collect(['EDENUSDT'],m.initial(['EDENUSDT']),blocked,lambda:NOW,signals=True)
        self.assertEqual(s['status'],'restricted');self.assertEqual(len(calls),1)
    def test_monitor_status_never_contains_credential_or_chat(self):
        monitor=m.Monitor(['BTCUSDT'],Path(self.tmp.name)/'monitor.json')
        tg.save_config(monitor.telegram_path,**config())
        # No live requests; prove configuration stays out of local endpoint.
        with patch.object(m,'collect',return_value=(state(),0)),patch.object(m,'milli_now',return_value=NOW):
            monitor.alerts.sender=self.sender
            monitor.run_once()
        raw=monitor.get().decode()
        self.assertNotIn(TOKEN,raw);self.assertNotIn('chat_id',raw);self.assertNotIn('credential',raw)
        self.assertEqual(json.loads(raw)['telegram']['status'],'ready')

if __name__=='__main__':unittest.main()
