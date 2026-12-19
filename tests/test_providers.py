"""Offline fixtures. The local HTTP test only calls a loopback server."""
from __future__ import annotations
from pathlib import Path
from http.client import HTTPConnection
from threading import Thread
from unittest import TestCase, main
from unittest.mock import patch, Mock
import json
import os

import app
from build import compile_desk
import providers as p

HERE = Path(__file__).resolve().parents[1]
TIME = "2026-05-14T13:30:00.235Z"
STAMP = p.parse_ts(TIME)

class Prices(TestCase):
    def test_compiled_matches_source(self):
        self.assertEqual(compile_desk(), (HERE/"AXIOM_Maker_V48.html").read_text(encoding="utf-8"))

    def test_clock_and_spread(self):
        with patch.object(p,"utc_ms",return_value=STAMP):
            for delta,expected in [(0,"OPEN"),(-15001,"STALE"),(6000,"CLOCK ERROR")]:
                self.assertEqual(p.quote(1,2,STAMP+delta,market="OPEN")["state"],expected)
            self.assertEqual(p.quote(1,2,STAMP-32000,market="CLOSED")["state"],"CLOSED")
            self.assertFalse(p.quote(1,2)["sourceTimed"])
            for x,y in [(1,1),(1,0),(-1,1),(1,float("nan")),(1,float("inf"))]:
                self.assertRaises(p.FeedError,p.quote,x,y)
            self.assertRaises(p.FeedError,p.parse_ts,"2026-05-14T13:00:00")
            self.assertRaises(p.FeedError,p.quote,1,2,bs=-1)

    def test_public_forex(self):
        get=Mock(return_value={"status":0,"data":[dict(symbol="USD_JPY",status="CLOSE",
                                   timestamp=TIME,bid="150.42",ask="150.44")]})
        self.assertEqual(p.public_fx("USD/JPY",get)["state"],"CLOSED")
        self.assertRaises(p.FeedError,p.public_fx,"USD/CAD",get)
        self.assertRaises(p.FeedError,p.public_fx,"GC",get)
        get.assert_called_once_with(p.GMO+"ticker")

    def test_minute_intersection(self):
        def get(url,params):
            self.assertEqual(params["date"],"20260514")
            self.assertEqual(params["symbol"],"USD_JPY")
            bid=params["priceType"]=="BID"
            rows=[{"openTime":str(STAMP+i*60000),"close":150 if bid else 150.01} for i in range(7)]
            if bid:
                rows[2]["close"]=151
                rows.pop(3)
            return {"data":rows,"status":0}
        with patch.object(p,"utc_ms",return_value=STAMP+6*60000):
            result=p.minute_history("USD/JPY","2026-05-14",get)
        self.assertEqual(len(result["points"]),4)
        self.assertEqual(result["skipped"],2)
        self.assertEqual(result["points"][0]["ms"],STAMP+60000)
        self.assertRaises(p.FeedError,p.minute_history,"USD/JPY","2000-01-01",get)
        self.assertRaises(p.FeedError,p.minute_history,"USD/JPY","invalid",get)

    def test_reference_pair(self):
        get=Mock(return_value=dict(base="USD",quote="JPY",date="2026-05-14",rate=150.2))
        self.assertEqual(p.benchmark("USD/JPY",get),{"day":"2026-05-14","rate":150.2})
        self.assertRaises(p.FeedError,p.benchmark,"USD/CAD",get)

    def test_practice_top_price(self):
        data={"prices":[{"instrument":"USD_JPY","tradeable":True,"time":TIME,
            "bids":[{"price":"150.0","liquidity":1},{"price":"150.12","liquidity":10}],
            "asks":[{"price":"151","liquidity":3},{"price":"150.14","liquidity":4}]}]}
        get=Mock(return_value=data)
        with patch.object(p,"utc_ms",return_value=STAMP):
            q=p.oanda("USD/JPY","123-456","test",get)
        self.assertEqual((q["bid"],q["ask"],q["bs"],q["as"],q["state"]),(150.12,150.14,10,4,"OPEN"))
        self.assertEqual(get.call_args.args[0],p.PRACTICE+"123-456/pricing")
        self.assertRaises(p.FeedError,p.oanda,"USD/JPY","x/y","test",get)

    def test_equity_feed_selection(self):
        get=Mock(return_value={"symbol":"TM","quote":dict(bp=180,ap=181,t=TIME)})
        self.assertEqual(p.alpaca("TM","demo","test",get)["ask"],181)
        self.assertEqual(get.call_args.kwargs["params"],{"feed":"iex"})
        self.assertRaises(p.FeedError,p.alpaca,"AAPL","demo","test",get)
        self.assertRaises(p.FeedError,p.alpaca,"CL","demo","test",get)

    def test_default_access_and_request_budget(self):
        h=p.DataHub()
        for source in ["demo","oanda","alpaca","unknown"]:
            self.assertRaises(p.FeedError,h.read,source,"USD/JPY")
        with patch.object(p,"benchmark",return_value={"rate":155}) as get:
            self.assertEqual(h.read("ecb","USD/JPY"),h.read("ecb","USD/JPY"))
            self.assertRaises(p.FeedError,h.read,"ecb","EUR/USD")
            get.assert_called_once()
        self.assertRaises(p.FeedError,p.request_json,p.DEMO+"trade/quotes",body={"test":"ignored"})

class Demo(TestCase):
    def setup_login(self):
        fx=dict(name="USDJPY",type="FOREX",tradableInstrumentId=543,routes=[
            {"id":151,"type":"TRADE"},{"id":157,"type":"INFO"}])
        symbols=[fx,{**fx,"name":"USDJPY.a","tradableInstrumentId":3},
                 {**fx,"name":"AUDUSD","type":"CFD"},
                 {**fx,"name":"EUR/USD"},{**fx,"name":"EURUSD","tradableInstrumentId":6}]
        self.get=Mock(side_effect=[
            {"accessToken":"unit"},
            {"accounts":[dict(id="12",accNum=2,status="ACTIVE"),dict(id=13,accNum=3,status="DISABLED")]},
            {"s":"ok","d":{"instruments":symbols}},
            {"s":"ok","d":{"ap":150.04,"bp":150.02,"bs":5,"as":7}}])
        d=p.TradeLockerDemo(self.get)
        self.assertEqual(d.login("local@example.invalid","test","fixture"),["12"])
        self.assertRaises(p.FeedError,d.select,"13")
        self.assertEqual(d.select("12"),["USD/JPY"])
        return d

    def test_demo_route_and_time(self):
        d=self.setup_login()
        self.assertRaises(p.FeedError,d.read,"EUR/USD")
        self.assertRaises(p.FeedError,d.read,"AUD/USD")
        hub=p.DataHub(d)
        q=hub.read("demo","USD/JPY")
        self.assertEqual(q["state"],"TIME UNKNOWN")
        self.assertFalse(q["sourceTimed"])
        self.assertRaises(p.FeedError,hub.read,"demo","USD/JPY")
        calls=self.get.call_args_list
        self.assertEqual([c.args[0] for c in calls],[p.DEMO+s for s in [
            "auth/jwt/token","auth/jwt/all-accounts","trade/accounts/12/instruments","trade/quotes"]])
        self.assertEqual(calls[-1].kwargs["params"],{"tradableInstrumentId":"543","routeId":"157"})
        self.assertEqual(calls[-1].kwargs["headers"],{"Authorization":"Bearer unit","accNum":"2"})
        self.assertTrue(all("body" not in c.kwargs for c in calls[1:]))
        self.assertNotIn("unit",json.dumps(hub.sources()))

    def test_denied_access(self):
        d=p.TradeLockerDemo(Mock(return_value={}))
        self.assertRaises(p.FeedError,d.login,"a","b","c")
        self.assertRaises(p.FeedError,d.login,"a","","c")
        self.assertRaises(p.FeedError,d.read,"USD/JPY")

class LocalDesk(TestCase):
    def test_user_configured_password(self):
        with patch.dict(os.environ,{"MARKET_MAKER_PASSWORD":"test"}), patch.object(app,"getpass",side_effect=["x","test"]):
            self.assertRaises(SystemExit,app.authorize)
            app.authorize()

    def test_loopback_bridge(self):
        hub=p.DataHub()
        http,url=app.server(hub)
        thread=Thread(target=http.serve_forever,daemon=True)
        thread.start()
        def call(path="/sources",key=None,extra=None,method="GET"):
            con=HTTPConnection("127.0.0.1",http.server_port,timeout=2)
            headers={} if not key else {"X-Desk-Key":key}
            headers.update(extra or {})
            con.request(method,path,headers=headers)
            resp=con.getresponse()
            result=resp.status,resp.read()
            con.close()
            return result
        try:
            key=url.split("#")[-1]
            self.assertEqual(call()[0],403)
            self.assertEqual(call(key=key,extra={"Origin":"https://example.invalid"})[0],403)
            self.assertEqual(call(key=key,extra={"Host":"other.invalid"})[0],403)
            status,body=call(key=key)
            self.assertEqual(status,200)
            self.assertEqual(json.loads(body)["demo"],[])
            self.assertNotIn(key.encode(),call("/")[1])
            self.assertEqual(call("/read?source=demo&symbol=USD%2FJPY",key)[0],400)
            self.assertEqual(call("/read",key,method="POST")[0],501)
            self.assertEqual(call("/providers.py",key)[0],404)
            with patch.object(hub,"read",side_effect=RuntimeError("secret")):
                status,body=call("/read?source=gmo&symbol=USD%2FJPY",key)
                self.assertEqual(status,502)
                self.assertNotIn(b"secret",body)
        finally:
            http.shutdown();http.server_close();thread.join()

if __name__=="__main__":
    main()
