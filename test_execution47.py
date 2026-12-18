from dataclasses import replace
from io import StringIO

import numpy as np
import pandas as pd
import pytest

from maker47 import Limits, run, sample_tape
from markets47 import BOOKS,FX,CASH,usd_returns


@pytest.mark.parametrize('symbol',list(BOOKS))
def test_instrument_accounting(symbol):
    b = BOOKS[symbol]
    limits = Limits(size=2,inventory=3,latency=3)
    raw = sample_tape(symbol,n=350)
    h,f = run(pd.read_csv(StringIO(raw.to_csv(index=False))),symbol,limits)
    assert h.inventory.abs().max() <= b.unit*limits.inventory
    assert (h.next_bid.dropna()>0).all()
    quotes = h[['next_bid','next_ask']].dropna()
    assert (quotes.next_bid<quotes.next_ask).all()
    assert np.allclose(quotes/b.tick,(quotes/b.tick).round())
    assert np.allclose(h.pnl_usd,h.inventory_move+h.passive_edge+h.taker_edge-h.fees)
    assert h.fees.iloc[-1]==pytest.approx(f.fee_usd.sum())
    assert f.edge_usd.sum()==pytest.approx(h.passive_edge.iloc[-1]+h.taker_edge.iloc[-1])
    fills = f[f.type=='Maker']
    assert len(fills)>0
    assert (fills.event>=fills.decision+limits.latency).all()
    for t in fills.itertuples():
        quote = h.loc[t.decision,'next_bid' if t.side=='Buy' else 'next_ask']
        assert quote==t.price
        assert t.quantity<=raw.loc[t.event,'size']


def test_conventions():
    assert BOOKS['GC'].multiple*BOOKS['GC'].tick==10
    assert BOOKS['CL'].multiple*BOOKS['CL'].tick==10
    assert BOOKS['USD/JPY'].usd(1500,150)==10
    p = pd.DataFrame({'USD/JPY':[150.,151.],'AUD/USD':[.60,.61],'USD/CAD':[1.2,1.3]})
    r = usd_returns(p).iloc[-1]
    assert r['USD/JPY']==pytest.approx(1/151)
    assert r['AUD/USD']==pytest.approx(.01/.6)
    assert r['USD/CAD']==pytest.approx(.1/1.3)
    assert not any(BOOKS[s].usd_base for s in CASH)


@pytest.mark.parametrize('field',['cross','repeat','badtime','tick','negative','missing','nonfinite','symbol'])
def test_invalid_events(field):
    d=sample_tape(n=20)
    if field=='cross': d.loc[1,'ask']=d.loc[1,'bid']
    if field=='repeat': d.loc[1,'sequence']=1
    if field=='badtime': d.loc[0,'time']=d.time.iloc[-1]
    if field=='tick': d.loc[1,'bid']+=.0001
    if field=='negative': d.loc[1,'size']=-1
    if field=='missing': d.drop(columns='trade',inplace=True)
    if field=='nonfinite': d.loc[1,'ask']=np.inf
    if field=='symbol': d.loc[1,'symbol']='AAPL'
    with pytest.raises(ValueError):
        run(d)


def test_gap_and_jump():
    for scenario,status in [('Feed outage','Stale feed'),('Price jump','Jump pause')]:
        d = sample_tape(scenario=scenario,n=400)
        h,_=run(d)
        assert h.loc[200,'status']==status
        assert h.loc[200:205,'next_bid'].isna().all()
        if scenario=='Feed outage':
            assert h.loc[200,'fills']==0
            assert pd.isna(h.loc[200,'resting_bid'])
    d=sample_tape(n=120)
    d.loc[35:,'sequence']+=10
    h,_=run(d)
    assert h.loc[35,'status']=='Sequence gap'
    assert h.loc[35,'fills']==0


def test_order_queue_then_last_close():
    d=sample_tape('AAPL',n=5)
    d[['bid','ask','bid_size','ask_size']]=[100.,100.02,100,100]
    d[['trade','side','size']]=[0.,'-',0]
    d.loc[1:2,['trade','side','size']]=[100.,'S',60]
    h,f=run(d,'AAPL',Limits(queue=1.,fixed_half=1.,fee_bps=0.),adaptive=False)
    assert h.loc[1,'inventory']==0
    assert h.loc[2,'inventory']==20
    assert h.iloc[-1].inventory==0
    assert f.type.tolist()==['Maker','Close']
    assert h.iloc[-1].pnl_usd==pytest.approx(0.)


def test_stops_and_reduction():
    d=sample_tape(n=350)
    h,f=run(d,limits=Limits(stop=True))
    assert f.empty and (h.status=='Manual stop').all()
    h,f=run(d,limits=Limits(fee_bps=10.,drawdown_usd=.001),adaptive=False)
    stop=h.index[h.status=='Drawdown limit'][0]
    assert h.loc[stop:,'next_ask'].isna().all()
    assert not len(f[(f.event>stop)&(f.type=='Maker')])
    h,f=run(d,limits=Limits(gross_usd=500.))
    assert h.gross_usd.max()<=500.
    h,f=run(d,limits=Limits(max_updates=1))
    assert 'Rate limit' in h.status.values


def test_same_prefix_identical_quotes():
    d=sample_tape(n=500)
    alt=d.copy()
    alt.loc[320:,['trade','bid','ask']]+=1.
    a,_=run(d)
    b,_=run(alt)
    pd.testing.assert_frame_equal(a.iloc[:320],b.iloc[:320])


def test_stress_suite_reproducible():
    from maker47 import challenge
    t=sample_tape('GC',n=130)
    result=challenge(t,'GC',Limits(fee_bps=0.,fee_unit=1.5))
    assert len(result)==5
    assert result.loc['Double fees','Fixed USD']<=result.loc['As configured','Fixed USD']
    assert np.allclose(result['Adaptive USD']-result['Fixed USD'],result['Difference USD'])
