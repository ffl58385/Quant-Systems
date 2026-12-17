import numpy as np
import pandas as pd

def sample_prices(seed=37,n=420):
    rng=np.random.default_rng(seed); idx=pd.bdate_range('2024-01-02',periods=n)
    common=rng.normal(.0002,.009,n); ret=common[:,None]*np.array([1,1.3,.2,.4])+rng.normal(0,.006,(n,4))
    close=pd.DataFrame(100*np.exp(np.cumsum(ret,axis=0)),index=idx,columns=['SPY','QQQ','GLD','TLT'])
    return close

def metrics(prices):
    p=prices.sort_index().dropna().astype(float)
    if len(p)<65 or p.index.has_duplicates or not np.isfinite(p).all().all() or (p<=0).any().any(): raise ValueError('Need 65 aligned positive observations.')
    r=p.pct_change().dropna(); eq=p/p.iloc[0]; dd=eq/eq.cummax()-1
    return r,eq,dd

def transport(x):
    x=np.asarray(x,float); q=(np.arange(1000)+.5)/1000; a,b=np.quantile(x[:len(x)//2],q),np.quantile(x[len(x)//2:],q)
    return a,b,float(np.sqrt(np.mean((a-b)**2)))

def bootstrap(x,seed=37,horizon=252,runs=1000,block=5):
    x=np.asarray(x,float)
    if not np.isfinite(x).all() or len(x)<block or (x<=-1).any(): raise ValueError('Invalid returns')
    rng=np.random.default_rng(seed); starts=rng.integers(len(x),size=(runs,int(np.ceil(horizon/block))))
    ix=(starts[:,:,None]+np.arange(block))%len(x)
    return np.cumprod(1+x[ix.reshape(runs,-1)[:,:horizon]],axis=1)
