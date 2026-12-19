"""Start a private, read-only AXIOM market data bridge on this computer."""
from argparse import ArgumentParser
from getpass import getpass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
import hmac
import json
import os
import secrets
import webbrowser

from providers import DataHub, TradeLockerDemo, FeedError

ROOT=Path(__file__).resolve().parent


def authorize():
    """Honor an existing single-user market maker password when one is configured."""
    import tomllib
    password=os.environ.get("MARKET_MAKER_PASSWORD","")
    for filename in [ROOT/".streamlit"/"secrets.toml",Path.home()/".streamlit"/"secrets.toml"]:
        if not password and filename.is_file():
            with filename.open("rb") as f:
                password=tomllib.load(f).get("MARKET_MAKER_PASSWORD","")
    if password and not hmac.compare_digest(str(password).encode(),getpass("Market maker password  ").encode()):
        raise SystemExit("Incorrect workspace password.")


def demo_login():
    print("TradeLocker DEMO only. Requests one account's FX quotes. No order actions.")
    email=getpass("Demo broker email  ").strip()
    server=getpass("Demo broker server name  ").strip()
    demo=TradeLockerDemo()
    accounts=demo.login(email,getpass("Demo broker password  "),server)
    selected=accounts[0]
    if len(accounts)>1:
        print("Choose a demo account ending in")
        for i,account in enumerate(accounts,1):
            print(i, "…"+account[-4:])
        choice=input("Account selection number  ")
        if not choice.isdigit() or not 1<=int(choice)<=len(accounts):
            raise FeedError("Invalid account selection.")
        selected=accounts[int(choice)-1]
    print("Available demo pairs", ", ".join(demo.select(selected)))
    return demo


def server(hub):
    key=secrets.token_urlsafe(32)
    page=(ROOT/"AXIOM_Maker_V48.html").read_bytes()

    class Desk(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass

        def send(self,status,body,kind="application/json"):
            data=body if isinstance(body,bytes) else json.dumps(body,allow_nan=False).encode()
            self.send_response(status)
            self.send_header("Content-Type",kind+"; charset=utf-8")
            self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","no-store")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Security-Policy","default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            host="127.0.0.1:"+str(self.server.server_port)
            if self.headers.get("Host")!=host or self.headers.get("Origin","http://"+host)!="http://"+host:
                return self.send(403,{"error":"Local access only."})
            path=urlsplit(self.path)
            if path.path=="/":
                return self.send(200,page,"text/html")
            if path.path not in ("/sources","/read"):
                return self.send(404,{})
            if not hmac.compare_digest(key.encode(),self.headers.get("X-Desk-Key","").encode()):
                return self.send(403,{"error":"Open the link from the local launcher again."})
            try:
                if path.path=="/sources":
                    return self.send(200,hub.sources())
                fields=parse_qs(path.query,max_num_fields=3)
                value=hub.read(fields["source"][0],fields["symbol"][0],fields.get("day",[""])[0])
                return self.send(200,value)
            except FeedError as exc:
                return self.send(400,{"error":str(exc)})
            except Exception:
                return self.send(502,{"error":"Unexpected provider data. The request was stopped."})

    http=ThreadingHTTPServer(("127.0.0.1",0),Desk)
    return http,"http://127.0.0.1:"+str(http.server_port)+"/#"+key


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--tradelocker-demo",action="store_true",help="Explicitly request a demo-only login")
    parser.add_argument("--oanda-practice",action="store_true",help="Enable OANDA practice pricing")
    parser.add_argument("--alpaca-iex",action="store_true",help="Enable IEX stock quotes via Alpaca")
    args=parser.parse_args()
    authorize()
    try:
        demo=demo_login() if args.tradelocker_demo else None
        practice=(getpass("Practice account ID  "),getpass("Practice token  ")) if args.oanda_practice else None
        equities=(getpass("Alpaca data key  "),getpass("Alpaca data secret  ")) if args.alpaca_iex else None
        http,url=server(DataHub(demo,practice,equities))
    except FeedError as exc:
        raise SystemExit(str(exc)) from None
    except (ValueError,KeyError,TypeError,AttributeError):
        raise SystemExit("Unexpected response during demo setup. No session started.") from None
    print("AXIOM Maker V48  /  Private browser link for this session")
    print(url,flush=True)
    print("Keep this window open. Press Control+C to disconnect.")
    webbrowser.open(url)
    try:
        http.serve_forever()
    except KeyboardInterrupt:
        print("Desk disconnected.")
    finally:
        http.server_close()


if __name__=="__main__":
    main()
