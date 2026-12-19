"""Read-only market data for a single local user. No broker order methods."""
from datetime import datetime, timezone, date
import json
import math
import re
import threading
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler

GMO = "https://forex-api.coin.z.com/public/v1/"
ECB = "https://api.frankfurter.dev/v2/rate/"
DEMO = "https://demo.tradelocker.com/backend-api/"
PRACTICE = "https://api-fxpractice.oanda.com/v3/accounts/"
IEX = "https://data.alpaca.markets/v2/stocks/"
FX = ("USD/JPY","EUR/USD","GBP/USD","AUD/USD","NZD/USD","USD/CAD")
GMO_FX = FX[:-1]
STOCKS = ("AAPL","MSFT","NVDA","TM","SPY","GLD","EWJ","USO")


class FeedError(Exception):
    """Only sanitized messages reach the UI."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request_json(url, params=None, headers=None, body=None):
    if body is not None and url != DEMO+"auth/jwt/token":
        raise FeedError("Only demo session login can send a request body.")
    if params:
        url += "?" + urlencode(params)
    headers = {"Accept":"application/json", "User-Agent":"AxiomMaker/48", **(headers or {})}
    payload = None
    if body is not None:
        payload=json.dumps(body).encode()
        headers["Content-Type"]="application/json"
    try:
        req=Request(url,data=payload,headers=headers)
        with build_opener(NoRedirect()).open(req,timeout=10) as response:
            content=response.read(8_000_001)
            if len(content)>8_000_000:
                raise FeedError("Response too large.")
            return json.loads(content)
    except HTTPError as exc:
        if exc.code==429:
            raise FeedError("Provider rate limit reached. Pause requests and try again later.") from None
        if exc.code in (401,403):
            raise FeedError("Access denied. Check local credentials, account permissions or session expiry.") from None
        raise FeedError("Provider request failed (HTTP %s)."%exc.code) from None
    except (OSError,ValueError,TimeoutError):
        raise FeedError("Network error or invalid reply. No replacement data was created.") from None


def utc_ms():
    return int(time.time()*1000)


def parse_ts(iso):
    t=datetime.fromisoformat(iso.replace("Z","+00:00"))
    if t.tzinfo is None:
        raise FeedError("Source timestamp has no timezone.")
    return int(t.timestamp()*1000)


def quote(bid,ask,stamp=None,bs=None,asksize=None,market="UNKNOWN"):
    bid,ask=float(bid),float(ask)
    if not (0<bid<ask<1e9):
        raise FeedError("Missing, locked or crossed bid and ask.")
    received=utc_ms()
    def size(x):
        if x is None:
            return None
        v=float(x)
        if not math.isfinite(v) or v<0:
            raise FeedError("Invalid displayed size.")
        return v or None
    state=market
    if market not in ("CLOSE","CLOSED","HALTED"):
        if stamp is None:
            state="TIME UNKNOWN"
        elif stamp>received+5000:
            state="CLOCK ERROR"
        elif received-stamp>15000:
            state="STALE"
    return dict(bid=bid,ask=ask,bs=size(bs),**{"as":size(asksize)},ms=stamp if stamp is not None else received,
                received=received,sourceTimed=stamp is not None,state=state)


def check_symbol(sym,allowed):
    if sym not in allowed:
        raise FeedError("This instrument is unavailable from the selected source.")


def public_fx(symbol,get=request_json):
    check_symbol(symbol,GMO_FX)
    raw=get(GMO+"ticker")
    if raw.get("status")!=0:
        raise FeedError("The FX provider reported an error.")
    entry=next((q for q in raw["data"] if q["symbol"]==symbol.replace("/","_")),None)
    if not entry:
        raise FeedError("The FX provider did not quote this pair.")
    return quote(entry["bid"],entry["ask"],parse_ts(entry["timestamp"]),
                 market="OPEN" if entry.get("status")=="OPEN" else "CLOSED")


def minute_history(symbol,day,get=request_json):
    check_symbol(symbol,GMO_FX)
    try:
        when=date.fromisoformat(day)
    except ValueError:
        raise FeedError("Select a valid session date.") from None
    if when<date(2023,10,28) or when>datetime.now(timezone.utc).date():
        raise FeedError("Choose a session from 28 October 2023 through today.")
    now=utc_ms()
    def side(name):
        payload=get(GMO+"klines",params={"symbol":symbol.replace("/","_"),"priceType":name,
                                        "interval":"1min","date":when.strftime("%Y%m%d")})
        if payload.get("status")!=0:
            raise FeedError("Provider could not deliver this session.")
        result={}
        for bar in payload["data"]:
            close=int(bar["openTime"])+60000
            if close in result:
                raise FeedError("Duplicate bar times in response.")
            if close<=now:
                result[close]=float(bar["close"])
        return result
    bids,asks=side("BID"),side("ASK")
    times=sorted(bids.keys()&asks.keys())
    rows=[dict(ms=t,bid=bids[t],ask=asks[t]) for t in times if 0<bids[t]<asks[t]<1e9]
    if len(rows)<4:
        raise FeedError("Insufficient complete quotes. Choose an earlier weekday.")
    return {"points":rows,"skipped":len(bids.keys()|asks.keys())-len(rows),"date":day}


def benchmark(symbol,get=request_json):
    check_symbol(symbol,FX)
    a,b=symbol.split("/")
    obj=get(ECB+symbol,params={"providers":"ECB"})
    if obj["base"]!=a or obj["quote"]!=b or not 0<float(obj["rate"])<1e8:
        raise FeedError("Invalid daily reference.")
    return {"day":date.fromisoformat(obj["date"]).isoformat(),"rate":float(obj["rate"])}


def oanda(symbol,account,token,get=request_json):
    check_symbol(symbol,FX)
    if not token or not re.fullmatch(r"[0-9-]+",account):
        raise FeedError("Set the local OANDA Practice account and token first.")
    pair=symbol.replace("/","_")
    obj=get(PRACTICE+account+"/pricing",params={"instruments":pair},headers={"Authorization":"Bearer "+token})
    row=next((q for q in obj["prices"] if q["instrument"]==pair),None)
    if not row or not row.get("bids") or not row.get("asks"):
        raise FeedError("The practice venue has no two-sided price.")
    bid=max(row["bids"],key=lambda x:float(x["price"]))
    ask=min(row["asks"],key=lambda x:float(x["price"]))
    return quote(bid["price"],ask["price"],parse_ts(row["time"]),bid.get("liquidity"),
                 ask.get("liquidity"),"OPEN" if row.get("tradeable") is True else "HALTED")


def alpaca(symbol,key,secret,get=request_json):
    check_symbol(symbol,STOCKS)
    if not key or not secret:
        raise FeedError("Set the local Alpaca data credentials first.")
    obj=get(IEX+symbol+"/quotes/latest",params={"feed":"iex"},
            headers={"APCA-API-KEY-ID":key,"APCA-API-SECRET-KEY":secret})
    if obj.get("symbol")!=symbol:
        raise FeedError("Unexpected quote symbol.")
    q=obj["quote"]
    return quote(q["bp"],q["ap"],parse_ts(q["t"]),q.get("bs"),q.get("as"),"OBSERVED")


def positive_id(value):
    if not re.fullmatch(r"[1-9][0-9]*",str(value)):
        raise FeedError("Invalid identifier in demo response.")
    return str(value)


class TradeLockerDemo:
    """Allowlist only login, discovery and best quotes on the demo host."""
    def __init__(self,get=request_json):
        self.get=get
        self._token=None
        self._accounts={}
        self._acc_num=None
        self._routes={}

    def login(self,email,password,server):
        if not all((email,password,server)):
            raise FeedError("Demo login requires the broker email, password and server.")
        answer=self.get(DEMO+"auth/jwt/token",body={"email":email,"password":password,"server":server})
        self._token=answer.get("accessToken")
        if not self._token:
            raise FeedError("No demo access token returned.")
        raw=self.get(DEMO+"auth/jwt/all-accounts",headers=self._headers())
        self._accounts={positive_id(a["id"]):positive_id(a["accNum"]) for a in raw["accounts"]
                        if a.get("status","ACTIVE").upper()=="ACTIVE"}
        if not self._accounts:
            raise FeedError("No active demo accounts are available.")
        return list(self._accounts)

    def _headers(self):
        if not self._token:
            raise FeedError("Start a demo session locally first.")
        auth={"Authorization":"Bearer "+self._token}
        if self._acc_num:
            auth["accNum"]=self._acc_num
        return auth

    def select(self,account):
        if account not in self._accounts:
            raise FeedError("Choose an account from the authorized demo list.")
        self._acc_num=self._accounts[account]
        self._routes={}
        data=self.get(DEMO+"trade/accounts/"+account+"/instruments",headers=self._headers())
        for row in data["d"]["instruments"]:
            # Refuse ambiguous matches and never map a CFD to an exchange future.
            name=re.sub(r"[/_ ]","",row["name"].upper())
            for sym in FX:
                if row.get("type")!="FOREX" or sym.replace("/","")!=name:
                    continue
                for route in row.get("routes",[]):
                    if route.get("type")=="INFO":
                        self._routes.setdefault(sym,set()).add((positive_id(route["id"]),
                                                    positive_id(row["tradableInstrumentId"])))
        if not self.symbols:
            raise FeedError("No unambiguous supported FX symbols on this demo server.")
        return self.symbols

    @property
    def symbols(self):
        return [s for s,ids in self._routes.items() if len(ids)==1]

    def read(self,symbol):
        check_symbol(symbol,self.symbols)
        route,inst=next(iter(self._routes[symbol]))
        obj=self.get(DEMO+"trade/quotes",headers=self._headers(),
                     params={"routeId":route,"tradableInstrumentId":inst})
        if obj.get("s")!="ok":
            raise FeedError("The demo quote request failed.")
        q=obj["d"]
        # The documented response lacks a source timestamp. Never label it fresh.
        return quote(q["bp"],q["ap"],bs=q.get("bs"),asksize=q.get("as"))


class DataHub:
    """One local API session. Throttle the provider, even across tabs."""
    def __init__(self,demo=None,practice=None,equities=None):
        self.demo,self.practice,self.equities=demo,practice,equities
        self.last={}
        self.cache={}
        self.lock=threading.Lock()

    def sources(self):
        return {"gmo":GMO_FX, "history":GMO_FX, "ecb":FX,
                "demo":self.demo.symbols if self.demo else [],
                "oanda":FX if self.practice else [],
                "alpaca":STOCKS if self.equities else []}

    def read(self,source,symbol,day=""):
        check_symbol(symbol,self.sources().get(source,()))
        clock=time.monotonic()
        cachekey=(source,symbol,day if source=="history" else "")
        with self.lock:
            if cachekey in self.cache and clock-self.cache[cachekey][0]<300:
                return self.cache[cachekey][1]
            if clock-self.last.get(source,-1e9)<(10 if source=="demo" else 2):
                raise FeedError("Please wait before requesting another quote.")
            self.last[source]=clock
        result={"gmo":lambda:public_fx(symbol),"history":lambda:minute_history(symbol,day),
                "ecb":lambda:benchmark(symbol),"demo":lambda:self.demo.read(symbol),
                "oanda":lambda:oanda(symbol,*self.practice),
                "alpaca":lambda:alpaca(symbol,*self.equities)}[source]()
        if source in ("history","ecb"):
            with self.lock:
                if len(self.cache)>=20:
                    self.cache.pop(next(iter(self.cache)))
                self.cache[cachekey]=(clock,result)
        return result

