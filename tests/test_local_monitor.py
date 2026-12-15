import http.client
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import local_monitor as m

NOW=3600000*1000+1000
def sample_rows(frame,change=1):
    step=m.FRAMES[frame]; end=NOW//step*step
    return [[end-step*(150-i),100+i*change,101+i*change,99+i*change,100+i*change,1,end-step*(149-i)-1] for i in range(150)]

class LocalMonitorTests(unittest.TestCase):
    def test_trend_and_closed_only(self):
        rows=sample_rows('1h')
        rows.append([NOW//3600000*3600000,100,101,99,100,1,(NOW//3600000+1)*3600000-1])
        self.assertEqual(m.analyze(rows,'1h',NOW)['direction'],'up')
    def test_continuity_and_staleness(self):
        rows=sample_rows('15m')
        with self.assertRaises(ValueError):m.analyze(rows[:-3],'15m',NOW)
        rows.pop(100)
        with self.assertRaises(ValueError):m.analyze(rows,'15m',NOW)
    def test_invalid_ohlc(self):
        rows=sample_rows('1h');rows[0][2]=0
        with self.assertRaises(ValueError):m.analyze(rows,'1h',NOW)
    def test_ticker_timestamp(self):
        good={'symbol':'BTCUSDT','lastPrice':'100','priceChangePercent':'5','closeTime':NOW-10}
        self.assertEqual(m.ticker(good,'BTCUSDT',NOW)['price'],100)
        with self.assertRaises(ValueError):m.ticker({**good,'closeTime':NOW-100000},'BTCUSDT',NOW)
        with self.assertRaises(ValueError):m.ticker(good,'ETHUSDT',NOW)
    def test_restricted_stops_requests(self):
        calls=[]
        def request(path,params):
            calls.append(path);raise HTTPError('https://fapi.binance.com',451,'restricted',{},None)
        result,delay=m.collect(['BTCUSDT','ETHUSDT'],m.initial(['BTCUSDT']),request,lambda:NOW)
        self.assertEqual(len(calls),1);self.assertEqual(result['status'],'restricted');self.assertEqual(delay,0)
    def test_rate_limit_wait(self):
        def request(*_):raise HTTPError('https://fapi.binance.com',429,'limited',{'Retry-After':'300'},None)
        result,delay=m.collect(['BTCUSDT'],m.initial(['BTCUSDT']),request,lambda:NOW)
        self.assertEqual(delay,300);self.assertEqual(result['status'],'rate-limited')
    def test_collection_and_deduplication(self):
        def request(path,params):
            if path.endswith('24hr'):return {'symbol':params['symbol'],'lastPrice':'200','priceChangePercent':'5','closeTime':NOW}
            rows=sample_rows(params['interval']);rows[-1][1:5]=[400,401,399,400]
            return rows
        first,_=m.collect(['BTCUSDT'],m.initial(['BTCUSDT']),request,lambda:NOW)
        self.assertEqual(first['status'],'ok');self.assertEqual(len(first['events']),1)
        second,_=m.collect(['BTCUSDT'],first,request,lambda:NOW)
        self.assertEqual(len(second['events']),1)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'state.json';m.atomic_save(path,second)
            self.assertEqual(m.load_events(path),second['events'])
    def test_loopback_routes_and_rebinding(self):
        with tempfile.TemporaryDirectory() as d:
            monitor=m.Monitor(['BTCUSDT'],Path(d)/'state.json')
            server=m.ThreadingHTTPServer(('127.0.0.1',0),m.handler(monitor))
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            def query(method,path,headers=None):
                conn=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=4)
                try:
                    conn.request(method,path,headers=headers or {});r=conn.getresponse()
                    return r.status,dict(r.getheaders()),r.read()
                finally:conn.close()
            try:
                code,headers,body=query('GET','/api/local-monitor')
                self.assertEqual(code,200);self.assertEqual(json.loads(body)['status'],'starting')
                self.assertEqual(headers['X-Frame-Options'],'DENY')
                self.assertEqual(query('GET','/api/local-monitor',{'Host':'evil.example'})[0],403)
                self.assertEqual(query('GET','/api/local-monitor',{'Origin':'https://evil.example'})[0],403)
                self.assertEqual(query('GET','/../scripts/local_monitor.py')[0],404)
                self.assertEqual(query('POST','/api/local-monitor')[0],405)
                self.assertEqual(query('GET','/')[0],200)
            finally:server.shutdown();server.server_close();thread.join()
if __name__=='__main__':unittest.main()
