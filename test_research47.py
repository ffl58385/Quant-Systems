from io import StringIO
from dataclasses import replace
import numpy as np
import pandas as pd
import pytest

from markets47 import BASKETS,demo_prices,usd_returns,load_daily
from research47 import (Settings, FIRST, BENCH, evaluate, factors_asof, ledger, stress_band,
                        pair_filter, minimum_variance, overfit, combine)

CFG = Settings(xgb=False)


def test_future_change_never_changes_prior_signals():
    p,v = demo_prices(BASKETS['Cross-asset'],n=443)
    cutoff=380
    q=p.copy()
    q.iloc[cutoff:,:]*=np.linspace(.82,1.08,len(p.columns))
    a,b=evaluate(p,v,CFG),evaluate(q,v,CFG)
    for group in ['states','pair']:
        pd.testing.assert_frame_equal(a[group].iloc[:cutoff-FIRST],b[group].iloc[:cutoff-FIRST])
    # Actual up is an outcome, never a feature.
    pd.testing.assert_frame_equal(a['predictions'].drop(columns='Actual up').iloc[:cutoff-FIRST],
                                  b['predictions'].drop(columns='Actual up').iloc[:cutoff-FIRST])
    for s in a['targets']:
        pd.testing.assert_frame_equal(a['targets'][s].iloc[:cutoff-FIRST],b['targets'][s].iloc[:cutoff-FIRST])
        assert a['targets'][s].abs().sum(axis=1).max()<=CFG.ceiling+1e-10
    assert np.allclose(a['states'].sum(axis=1),1.)
    assert np.allclose(a['weights'].sum(axis=1),1.)
    assert a['net'].index.equals(p.index[FIRST+2:])
    assert (a['folds']['Last training outcome']<a['folds']['First decision']).all()
    assert (a['folds']['First decision']<a['folds']['First execution']).all()
    assert (a['folds']['First execution']<a['folds']['First P&L']).all()
    assert not a['net'].isna().any().any()
    assert (a['scores']['Double cost']<=a['scores']['Net return']+1e-10).all()


def test_settlement_costs_and_borrow():
    p,_=demo_prices(('AAPL','SPY'),n=390)
    w=pd.DataFrame(0.,columns=p.columns,index=p.index[FIRST:-2])
    w.iloc[0,0]=.5
    cfg=Settings(fee=1.,half_spread=2.,slip=1.,borrow=0.)
    pnl=ledger(p,usd_returns(p),w,cfg)
    assert pnl.Price.iloc[0]==pytest.approx(.5*(p.AAPL.iloc[FIRST+2]/p.AAPL.iloc[FIRST+1]-1))
    assert pnl.Cost.iloc[0]==pytest.approx(.0002)
    assert pnl.Turnover.iloc[1]>0
    assert pnl.Cost.iloc[2:].sum()==0
    w.iloc[-1,0]=-.5
    short=ledger(p,usd_returns(p),w,replace(cfg,borrow=10.))
    assert short.Financing.iloc[-1]<0
    assert short.Turnover.iloc[-1]>.9


def test_information_not_available_before_publication():
    p,_=demo_prices(('AAPL','SPY'),n=380)
    release=p.index[260]
    facts=pd.DataFrame({'asof':[release],'symbol':['AAPL'],'quality':[2.5],'carry_pct':[2.]})
    q=factors_asof(facts,p)['quality']
    assert q.loc[:release].isna().all().all()
    assert q.iloc[261,0]==2.5
    assert q.iloc[:,1].isna().all()


def test_pair_gate_and_hedge_ratio():
    rng=np.random.default_rng(44)
    b=np.cumsum(rng.normal(0,.02,450))+4
    a=.4+1.2*b+rng.normal(0,.003,450)
    x,y=pd.Series(np.exp(a)),pd.Series(np.exp(b))
    z,pval,ok=pair_filter(x,y,280,440,CFG)
    assert pval<.05 and ok and abs(z[-1,0]-1.2)<.05
    assert abs(z[:,2]).sum()>0
    z,pval,ok=pair_filter(x,x,280,440,CFG)
    assert not ok and not z[:,2].any()


def test_portfolio_and_diagnostics():
    rng=np.random.default_rng(47)
    x=pd.DataFrame(rng.normal(size=(360,6))*.01)
    w=minimum_variance(x.values)
    assert np.min(w)>=0 and np.max(w)<=.400001 and sum(w)==pytest.approx(1.)
    pbo,count=overfit(x)
    assert 0<=pbo<=1 and count==20
    assert np.isnan(overfit(x*0)[0])
    z=stress_band(x[0])
    assert (z['5th']<=z.Median).all() and (z.Median<=z['95th']).all()
    pd.testing.assert_frame_equal(z,stress_band(x[0]))


def test_selector_has_no_pending_return_leakage():
    x=pd.DataFrame(np.random.default_rng(3).normal(size=(210,6)))
    state=pd.DataFrame({'High volatility':np.zeros(len(x))})
    a,b=combine(x,state)
    y=x.copy()
    y.iloc[83:]*=-10.
    c,d=combine(y,state)
    pd.testing.assert_frame_equal(a.iloc[:85],c.iloc[:85])
    pd.testing.assert_frame_equal(b.iloc[:85],d.iloc[:85])


@pytest.mark.parametrize('group',list(BASKETS))
def test_template(group):
    p,v=demo_prices(BASKETS[group],n=420)
    sample=pd.concat([p,v.dropna(how='all',axis=1).add_suffix('_volume')],axis=1)
    x,u=load_daily(StringIO(sample.to_csv()))
    assert np.allclose(p,x)
    assert np.allclose(v,u,equal_nan=True)
    with pytest.raises(ValueError):
        load_daily(StringIO(pd.concat([sample,sample.tail(1)]).to_csv()))


def test_unknown_symbol():
    p,_=demo_prices(('SPY','EWJ'),n=400)
    p.columns=['SPY','UNSUPPORTED']
    with pytest.raises(ValueError):
        load_daily(StringIO(p.to_csv()))
