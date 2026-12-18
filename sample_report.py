"""Rebuild the standalone, read-only sample report from these same V47 engines."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
from maker47 import SCENARIOS,Limits,run,sample_tape,summary
from markets47 import BASKETS,BOOKS,FX,demo_prices
from research47 import evaluate, Settings


def data():
    markets = {}
    for name, b in BOOKS.items():
        fee, flat = (0.,1.5) if b.group=='Futures' else ((.025,0.) if name in FX else (0.,.001))
        cfg = Limits(fee_bps=fee,fee_unit=flat)
        samples = {}
        for scenario in SCENARIOS:
            d = sample_tape(name,scenario)
            h,f = run(d,name,cfg)
            u,g = run(d,name,cfg,False)
            # Downsample for display. Retain every event near the stress and the end.
            ix = sorted(set(range(0,len(d),10)) | set(range(738,775)) | set(range(1470,1500)))
            chart = pd.DataFrame({'a':h.pnl_usd,'f':u.pnl_usd,'b':h.next_bid,
                'o':h.next_ask,'q':h.inventory,'s':h.status,'m':h.mid,'i':h.event})
            triggers = h[~h.status.isin(['Quoting','Run-off','Session end','Cooling down'])]
            samples[scenario] = dict(
                a=summary(h,f), f=summary(u,g),
                firstAlert=int(triggers.event.iloc[0]) if len(triggers) else None,
                pnl=h.iloc[-1][['passive_edge','inventory_move','taker_edge','fees']].to_list(),
                rows=json.loads(chart.iloc[ix].to_json(orient='values',double_precision=7)))
        markets[name] = dict(label=b.description,group=b.group,unit=b.unit,tick=b.tick,
                             multiplier=b.multiple,samples=samples)
    tests = {}
    for name, names in BASKETS.items():
        p,v = demo_prices(names)
        result = evaluate(p,v,Settings(xgb=False))
        tests[name] = dict(names=names,table=json.loads(result['scores'].reset_index().to_json(orient='records')),
             equity={k:y.round(6).tolist() for k,y in (1+result['net']).cumprod().items()},
             dates=result['net'].index.strftime('%Y-%m-%d').tolist())
    return {'books':markets,'lab':tests}


if __name__=='__main__':
    base=Path(__file__).resolve().parent
    output=base/'AXIOM_V47_Sample.html'
    content=json.dumps(data(), default=lambda v:v.item(), ensure_ascii=False, allow_nan=False, separators=(',',':'))
    html=(base/'sample_template.html').read_text()
    output.write_text(html.replace('/*REPORT_DATA*/',content),encoding='utf-8')
    print(output)

