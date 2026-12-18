from io import StringIO
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from markets47 import BASKETS,demo_prices,historical,load_daily
from research47 import evaluate,Settings


def test_history_adapter_excludes_latest_and_aligns_clocks(monkeypatch):
    import yfinance as yf
    class Fixture:
        def __init__(self,name):
            self.tz='Asia/Tokyo' if name=='JPY=X' else 'America/New_York'
        def history(self,**kwargs):
            assert kwargs['auto_adjust']
            ix=pd.bdate_range('2022-01-03',periods=425,tz=self.tz)
            d=pd.DataFrame({'Close':100+np.arange(425)/100,'Volume':1000.},index=ix)
            return d.drop(ix[16]) if self.tz=='Asia/Tokyo' else d
    monkeypatch.setattr(yf,'Ticker',Fixture)
    p,v=historical(('USD/JPY','SPY'))
    assert p.shape==(423,2)
    assert p.index.tz is None and p.iloc[-1,0]==104.23
    assert v['USD/JPY'].isna().all() and v['SPY'].notna().all()


def test_factors_from_csv():
    p,v=demo_prices(BASKETS['Stocks · US & Japan'],n=380)
    frame=pd.DataFrame({'asof':['2023-02-01']*len(p.columns),'symbol':p.columns,
                        'quality':np.arange(len(p.columns)),'carry_pct':3.})
    data=pd.concat([p,v.add_suffix('_volume')],axis=1)
    pp,vv=load_daily(StringIO(data.to_csv()))
    result=evaluate(pp,vv,Settings(xgb=False),pd.read_csv(StringIO(frame.to_csv(index=False))))
    assert 'quality' in result['factors']
    assert result['pnl']['Equal weight'].Financing.sum()>0


def test_daily_corrupt():
    p,_=demo_prices(('USD/JPY','EWJ'),n=400)
    for bad in [0,-20,np.inf,np.nan]:
        broken=p.copy()
        broken.iloc[100,0]=bad
        with pytest.raises(ValueError):
            load_daily(StringIO(broken.to_csv()))
