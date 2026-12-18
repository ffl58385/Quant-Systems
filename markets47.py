"""The V47 instrument registry. Reference levels are fictional scenario anchors."""
from dataclasses import dataclass
import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Instrument:
    description: str
    group: str
    reference: float
    tick: float
    unit: int              # native quantity in one default quote
    multiple: int = 1      # price points to money, per native unit
    usd_base: bool = False

    def usd(self, quote_money, mid):
        return quote_money / mid if self.usd_base else quote_money

    def notional(self, quantity, mid):
        return abs(quantity) * self.multiple * (1. if self.usd_base else mid)


BOOKS = {
    'USD/JPY': Instrument('US dollar / Japanese yen', 'FX', 150, .001, 10000, 1, True),
    'AUD/USD': Instrument('Australian dollar / US dollar', 'Commodity FX', .67, .00001, 10000),
    'USD/CAD': Instrument('US dollar / Canadian dollar', 'Commodity FX', 1.36, .00001, 10000, 1, True),
    'NZD/USD': Instrument('New Zealand dollar / US dollar', 'Commodity FX', .61, .00001, 10000),
    'EUR/USD': Instrument('Euro / US dollar', 'FX', 1.08, .00001, 10000),
    'GBP/USD': Instrument('British pound / US dollar', 'FX', 1.28, .00001, 10000),
    'GC': Instrument('Gold futures · 100 oz', 'Futures', 2600, .10, 1, 100),
    'CL': Instrument('WTI crude futures · 1,000 bbl', 'Futures', 75, .01, 1, 1000),
    'SPY': Instrument('S&P 500 ETF', 'ETF', 550, .01, 100),
    'EWJ': Instrument('Japan equity ETF', 'ETF', 70, .01, 100),
    'GLD': Instrument('Gold ETF', 'ETF', 240, .01, 100),
    'USO': Instrument('US Oil Fund', 'ETF', 72, .01, 100),
    'AAPL': Instrument('Apple', 'Stock', 210, .01, 100),
    'MSFT': Instrument('Microsoft', 'Stock', 435, .01, 100),
    'NVDA': Instrument('NVIDIA', 'Stock', 135, .01, 100),
    'TM': Instrument('Toyota ADR', 'Stock', 190, .01, 100),
}
FX = {'USD/JPY':'JPY=X', 'AUD/USD':'AUDUSD=X', 'USD/CAD':'CAD=X',
      'NZD/USD':'NZDUSD=X', 'EUR/USD':'EURUSD=X', 'GBP/USD':'GBPUSD=X'}
# Keep the old cash-only OMS denominated in USD, including USD-quoted FX pairs.
CASH = {s: FX.get(s,s) for s in ('SPY','GLD','EWJ','AAPL','AUD/USD','NZD/USD','EUR/USD')}
BASKETS = {
    'FX · Japan & US': ('USD/JPY','EUR/USD','AUD/USD','USD/CAD','NZD/USD','GBP/USD'),
    'Commodity currencies': ('AUD/USD','NZD/USD','USD/CAD','USD/JPY'),
    'Commodities · funds': ('GLD','SLV','USO','CPER','DBA'),
    'Stocks · US & Japan': ('AAPL','MSFT','NVDA','TM','SONY','SPY','EWJ'),
    'Cross-asset': ('USD/JPY','AUD/USD','USD/CAD','NZD/USD','GLD','USO','CPER','DBA','SPY','EWJ'),
}
DAILY = {s: FX.get(s,s) for basket in BASKETS.values() for s in basket}
DATA_LABELS = {'GLD':'Gold fund','USO':'Crude oil fund','SLV':'Silver fund',
               'CPER':'Copper fund','DBA':'Agriculture fund','SONY':'Sony ADR',
               **{s:v.description for s,v in BOOKS.items()}}
DATES = 'Date'


def demo_prices(symbols, n=756, seed=47):
    """Generate each series independently of the UI selection and column order."""
    idx = pd.bdate_range('2023-01-03', periods=n, name=DATES)
    rng = np.random.default_rng(seed)
    z = rng.standard_normal((n,5))
    state = np.repeat([.3, -.25, 0, .05, -.12, .14], 63)
    phase = np.resize(state,n)
    vol = np.where((np.arange(n)//63)%6==3, 1.9, 1.)
    usd = .004*(z[:,0]+phase)
    stocks = .009*(z[:,1]+phase*.5)
    goods = .008*z[:,2]-.3*usd
    levels, volumes = {}, {}
    for i,s in enumerate(DAILY):
        shock = np.random.default_rng(seed+100+i).standard_normal(n)
        if s in FX:
            ret = usd*(1 if BOOKS[s].usd_base else -1) + .003*shock
            ret += goods*{'AUD/USD':.55,'NZD/USD':.42,'USD/CAD':-.35}.get(s,0)
            if s=='USD/JPY':
                ret += .002*z[:,3]
        elif s in BASKETS['Commodities · funds']:
            ret = goods + (.012 if s=='USO' else .006)*shock
        else:
            ret = stocks + .00018 + (.004 if s in ('EWJ','SPY') else .011)*shock
        base = BOOKS[s].reference if s in BOOKS else 55.
        levels[s] = base*np.exp(np.cumsum(ret*vol))
        if s not in FX:
            volumes[s] = np.random.default_rng(seed+300+i).lognormal(15,.5,n).round()
    return (pd.DataFrame(levels,index=idx)[list(symbols)],
            pd.DataFrame(volumes,index=idx).reindex(columns=symbols))


def aligned(prices, volumes=None):
    if not 2 <= len(prices.columns) <= 12 or not set(prices).issubset(DAILY):
        raise ValueError('Choose 2–12 supported daily instruments. Use the template column names.')
    if not isinstance(prices.index, pd.DatetimeIndex) or prices.index.hasnans:
        raise ValueError('Dates must be valid daily timestamps.')
    if prices.index.has_duplicates or not prices.index.is_monotonic_increasing or prices.columns.has_duplicates:
        raise ValueError('Use unique columns and strictly increasing dates.')
    if not 380 <= len(prices) <= 5000:
        raise ValueError('Supply 380–5,000 complete daily rows for the comparison.')
    p = prices.astype(float).copy()
    if not np.isfinite(p.values).all() or (p<=0).any().any() or (p.nunique()<20).any():
        raise ValueError('Require finite, positive, varying prices on every aligned date.')
    v = pd.DataFrame(index=p.index,columns=p.columns,dtype=float)
    if volumes is not None:
        v = volumes.reindex_like(p).astype(float)
        if (v<0).any().any() or np.isinf(v.values).any():
            raise ValueError('Volumes must be nonnegative and finite when supplied.')
    return p,v


def load_daily(file):
    d = pd.read_csv(file,nrows=5001)
    if DATES not in d:
        raise ValueError('Missing Date column. Use YYYY-MM-DD.')
    d.index = pd.to_datetime(d.pop(DATES),format='%Y-%m-%d').rename(DATES)
    vol = [s for s in d if s.endswith('_volume')]
    prices = d.drop(columns=vol)
    if not all(s[:-7] in prices for s in vol):
        raise ValueError('Every volume column must have a matching price column.')
    return aligned(prices, d[vol].rename(columns=lambda s:s[:-7]))


def historical(symbols):
    import yfinance as yf
    prices, volumes = {}, {}
    for s in symbols:
        raw = yf.Ticker(DAILY[s]).history(period='5y',interval='1d',auto_adjust=True,timeout=10)
        if raw.empty or len(raw)<381:
            raise ValueError(f'Insufficient history for {s}. Try a prices CSV.')
        raw = raw.iloc[:-1].copy()
        raw.index = raw.index.tz_localize(None).normalize().rename(DATES)
        prices[s] = raw.Close
        if s not in FX and 'Volume' in raw:
            volumes[s] = raw.Volume
    p = pd.DataFrame(prices).sort_index().dropna()
    return aligned(p, pd.DataFrame(volumes))


def usd_returns(p):
    """Daily USD P&L per USD of initial base notional. FX resets each session."""
    r = p.pct_change(fill_method=None)
    for s in p:
        if s in FX and BOOKS[s].usd_base:
            r[s] = 1 - p[s].shift(1)/p[s]
    return r

