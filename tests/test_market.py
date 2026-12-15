import json, math, unittest, sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import market_snapshot as m
from publish_snapshot import valid

class MarketTests(unittest.TestCase):
    def test_closed_only(self):
        start=3600000*100
        now=start+7200000+1000
        rows=[[start,0,0,0,'100',0,start+3599999],[start+3600000,0,0,0,'105',0,start+7199999],[start+7200000,0,0,0,'999',0,start+10799999]]
        r=m.candle_summary(rows,now)
        self.assertEqual(r['price'],105);self.assertAlmostEqual(r['changePct'],5)
    def test_stale_rejected(self):
        with self.assertRaises(ValueError):m.candle_summary([[0,0,0,0,1,0,3599999],[3600000,0,0,0,2,0,7199999]],20000000)
    def test_nan_rejected(self):
        with self.assertRaises(ValueError):m.candle_summary([[0,0,0,0,'NaN',0,3599999]],3600000)
    def test_unknown_host(self):
        with self.assertRaises(ValueError):m.fetch('https://evil.example/api')
    def test_bad_scheme(self):
        with self.assertRaises(ValueError):m.fetch('http://fapi.binance.com')
    def test_xxe_refused(self):
        with self.assertRaises(ValueError):m.feed_items(b'<!DOCTYPE x [<!ENTITY a "test">]><rss/>',m.FEEDS[0])
    def test_news_url_filter(self):
        data=b'<rss><channel><item><title>Crypto policy</title><link>https://www.sec.gov/news/1</link><pubDate>Mon, 14 Dec 2026 12:00:00 GMT</pubDate></item><item><title>Crypto phishing</title><link>https://evil.example</link><pubDate>Mon, 14 Dec 2026 12:00:00 GMT</pubDate></item></channel></rss>'
        self.assertEqual(len(m.feed_items(data,m.FEEDS[1])),1)
    def test_bad_source_never_market(self):
        with patch.object(m,'fetch',side_effect=TimeoutError()):
            a,b=m.market_one('BTCUSDT',m.milli_now());self.assertIsNone(a);self.assertEqual(b['error'],'Network/timeout')
    def test_valid_snapshot(self):
        sample={'schemaVersion':1,'checkedAt':1,'pairs':[],'news':[]}
        self.assertTrue(valid(sample))
        self.assertFalse(valid({**sample,'privateBalance':123}))
    def test_credentials_in_snapshot_rejected(self):
        sample={'schemaVersion':1,'checkedAt':1,'pairs':[],'news':[],'marketSource':'sk-'+'x'*30}
        self.assertFalse(valid(sample))
    def test_fake_pair_rejected(self):
        self.assertFalse(valid({'schemaVersion':1,'checkedAt':1,'pairs':[{'symbol':'FAKE'}],'news':[]}))

if __name__=='__main__':unittest.main()

class HostedPolicyTests(unittest.TestCase):
    @patch.object(m,'news_one',return_value=([],{'name':'test','ok':True,'error':None}))
    @patch.object(m,'spot_context',return_value={'ok':True,'source':'Kraken Spot'})
    @patch.object(m,'market_one')
    def test_hosted_mode_does_not_retry_restricted_exchange(self,market,spot,news):
        snapshot=m.collect(allow_binance=False)
        market.assert_not_called()
        self.assertEqual(snapshot['pairs'],[])
        self.assertTrue(snapshot['spotContext']['ok'])
        self.assertIn('HTTP 451',snapshot['marketErrors'][0]['error'])
