"""Walk-forward research for FX, commodity funds and USD-listed equities."""
from dataclasses import dataclass
import itertools
import math
import warnings
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import norm, skew, kurtosis, rankdata
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from statsmodels.tsa.stattools import coint
from threadpoolctl import threadpool_limits
from markets47 import BOOKS, FX, aligned, usd_returns

STATES = ['Downtrend','Range','Uptrend','High volatility']
BENCH = 'Equal weight'
SLEEVES = ['Trend','Reversion','Factor rank','Pairs','Regime','ML vote']
MODELS = ['Logistic','Forest','Gradient boost']
FIRST = 252


@dataclass(frozen=True)
class Settings:
    fee: float = .2            # per side, basis points
    half_spread: float = .5
    slip: float = .5
    borrow: float = 2.         # % p.a., short securities
    ceiling: float = 1.
    target: float = .10
    refit: int = 63
    entry: float = 1.75
    threshold: float = .55
    pair_p: float = .05
    xgb: bool = True


def factors_asof(frame, p):
    """Use only records published strictly before each decision session."""
    if frame is None:
        return {}
    d = frame.copy()
    cols = [s for s in ['carry_pct','value','quality','macro'] if s in d]
    if not {'asof','symbol'}.issubset(d) or not cols or len(d)>50000 or d.empty:
        raise ValueError('Use asof, symbol and one or more factor columns. Maximum 50,000 rows.')
    d['asof'] = pd.to_datetime(d['asof'],format='%Y-%m-%d')
    if d['asof'].isna().any() or not d.symbol.isin(p.columns).all() or d.duplicated(['asof','symbol']).any():
        raise ValueError('Use unique publication dates per selected symbol.')
    d[cols] = d[cols].astype(float)
    if np.isinf(d[cols]).any().any() or ('carry_pct' in d and (d.carry_pct.abs()>100).any()):
        raise ValueError('Check factor values. Carry must be between −100% and 100% per year.')
    result = {}
    for s in cols:
        x = d.pivot(index='asof',columns='symbol',values=s).sort_index()
        # Date-only releases are effective from the following calendar day.
        x.index += pd.Timedelta(days=1)
        result[s] = x.reindex(x.index.union(p.index)).ffill().reindex_like(p)
    return result


def scale(weights, gross):
    return weights.div(weights.abs().sum(axis=1).clip(lower=1),axis=0).mul(gross,axis=0)


def ranks(x):
    count = x.count(axis=1)
    return (x.rank(axis=1).sub((count+1)/2,axis=0).div(((count-1)/2).clip(lower=.5),axis=0)
            .where(count>=2,axis=0))


def factor_rank(p,v,extra):
    # Exposure to high FX quotes means long base currency / short quote currency.
    mom = ranks(p.shift(5)/p.shift(63)-1)
    vol = ranks(-usd_returns(p).rolling(42).std())
    trade = ranks(np.log1p((p*v).where(v>0)).rolling(21).mean())
    data = {'Momentum':mom,'Low vol':vol,'Liquidity':trade}
    for name,x in extra.items():
        data[name] = ranks(x)
    score = sum(x.fillna(0) for x in data.values()) / sum(
        x.notna().astype(int) for x in data.values()).clip(lower=1)
    return score, data


def filter_states(train, test):
    """Fit a 4-state diagonal Gaussian HMM on training observations only."""
    from hmmlearn.hmm import GaussianHMM
    z = StandardScaler().fit(train)
    x = z.transform(train)
    model = GaussianHMM(n_components=4,covariance_type='diag',n_iter=30,
                        tol=.001,random_state=47,implementation='scaling',
                        init_params='',transmat_prior=1.+np.eye(4)*2)
    model.startprob_ = np.full(4,.25)
    model.transmat_ = .92*np.eye(4)+.02
    model.means_ = np.array([[-.2,-1,-.1],[0,0,-.5],[.2,1,-.1],[0,0,1.3]])
    model.covars_ = np.ones((4,3))
    model.fit(x)
    means = model.means_
    hi = int(np.argmax(means[:,2]))
    order = sorted([j for j in range(4) if j!=hi],key=lambda j:means[j,1])+[hi]
    # Filtering, never smoothing with later test observations.
    probs = model.startprob_
    cov = np.maximum(np.diagonal(model.covars_,axis1=1,axis2=2),1e-5)
    out = []
    for i,row in enumerate(np.vstack([x,z.transform(test)])):
        ll = -.5*np.sum(np.log(cov)+(row-means)**2/cov,axis=1)
        prior = probs@model.transmat_ if i else probs
        probs = np.maximum(prior,1e-15)*np.exp(ll-ll.max())
        probs /= probs.sum()
        if i>=len(train):
            out.append(probs[order])
    if not np.isfinite(out).all():
        raise ValueError('Unstable state estimates. Use a longer, more varied sample.')
    return np.array(out)


def pair_filter(a,b,start,end,cfg):
    """Engle–Granger gate, then Kalman innovation and dynamic log hedge ratio."""
    left = max(0,start-504)
    x,y = np.log(b.to_numpy()),np.log(a.to_numpy())
    xt,yt = x[left:start],y[left:start]
    if np.std(xt)<1e-9 or np.std(yt)<1e-9:
        return np.zeros((end-start,4)),1.,False
    beta,intercept = np.polyfit(xt,yt,1)
    eps = yt-intercept-beta*xt
    if np.std(eps)<1e-7:
        return np.zeros((end-start,4)),1.,False
    with warnings.catch_warnings():
        warnings.simplefilter('ignore',UserWarning)
        pval = float(coint(yt,xt,trend='c',maxlag=4,autolag='aic')[1])
    ok = bool(np.isfinite(pval) and pval<=cfg.pair_p and .05<=abs(beta)<=4)
    center = xt.mean()
    state = np.array([intercept+center*beta,beta])
    obs_var = max(1e-8,np.var(eps,ddof=2))
    cov = np.diag([.01*obs_var,.001])
    direction = 0
    rows = []
    for i in range(start,end):
        h = np.array([1.,x[i]-center])
        cov += np.diag([.001*obs_var,.000002])
        innovation = y[i]-h@state
        var = h@cov@h+obs_var
        z = innovation/np.sqrt(var)
        gain = cov@h/var
        state += gain*innovation
        cov -= np.outer(gain,h@cov)
        hedge = state[1]
        if not ok or not .05<=abs(hedge)<=4 or abs(z)>4:
            direction = 0
        elif direction and direction*z>=-.35:
            direction = 0
        elif not direction and abs(z)>=cfg.entry:
            direction = -np.sign(z)
        rows.append([hedge,z,direction,innovation])
    return np.array(rows),pval,ok


def classifiers(use_xgb):
    models = [make_pipeline(StandardScaler(),LogisticRegression(C=.15,max_iter=400)),
        RandomForestClassifier(n_estimators=60,min_samples_leaf=14,max_depth=4,n_jobs=1,random_state=47),
        GradientBoostingClassifier(n_estimators=35,max_depth=2,min_samples_leaf=12,learning_rate=.04,random_state=47)]
    names = MODELS.copy()
    if use_xgb:
        try:
            from xgboost import XGBClassifier
        except (ImportError,OSError) as exc:
            raise ValueError('XGBoost could not load. Turn it off to use the three core models.') from exc
        models.append(XGBClassifier(n_estimators=35,max_depth=2,min_child_weight=10,
                                    learning_rate=.05,n_jobs=1,random_state=47))
        names.append('XGBoost')
    return names,models


def out_of_sample(p, r, cfg):
    main,peer = p.columns[:2]
    close,ret = p[main],r[main]
    vol = ret.rolling(21).std()
    stats = pd.DataFrame({'r':ret,'trend':ret.rolling(10).mean(),'vol':vol})
    x = pd.DataFrame({'r':ret,'weekly':close.pct_change(5),'monthly':close.pct_change(21),
        'quarter':close.pct_change(63),'vol':vol,'range':close/close.rolling(21).mean()-1,
        'peer':r[peer].rolling(5).sum(),'market':r.mean(axis=1).rolling(5).sum(),
        'corr':ret.rolling(21).corr(r[peer])}).replace([np.inf,-np.inf],np.nan).fillna(0.)
    label = ret.shift(-2)
    ix = p.index[FIRST:-2]
    states = pd.DataFrame(index=ix,columns=STATES,dtype=float)
    pair = pd.DataFrame(index=ix,columns=['Hedge','Z','Signal','Innovation'],dtype=float)
    names,_ = classifiers(cfg.xgb)
    predictions = pd.DataFrame(index=ix,columns=names+['Base rate'],dtype=float)
    folds = []
    with threadpool_limits(limits=1):
        for start in range(FIRST,len(p)-2,cfg.refit):
            end = min(start+cfg.refit,len(p)-2)
            span = p.index[start:end]
            lo = max(63,start-504)
            # Last label used is the return realized at start-1, before decision start.
            train = slice(lo,start-2)
            y = (label.iloc[train]>0).astype(int)
            if len(y)<100 or y.nunique()<2:
                raise ValueError('The training window needs both positive and nonpositive returns.')
            predictions.loc[span,'Base rate'] = y.mean()
            for name,model in zip(*classifiers(cfg.xgb)):
                model.fit(x.iloc[train],y)
                predictions.loc[span,name] = model.predict_proba(x.loc[span])[:,1]
            states.loc[span] = filter_states(stats.iloc[lo:start],stats.loc[span])
            pp,prob,passed = pair_filter(p[main],p[peer],start,end,cfg)
            pair.loc[span] = pp
            folds.append({'Training from':p.index[lo],'Last ML feature':p.index[start-3],
                          'Last training outcome':p.index[start-1],'First decision':p.index[start],
                          'First execution':p.index[start+1],'First P&L':p.index[start+2],
                          'Last P&L':p.index[end+1],'Train rows':len(y),'Test rows':len(span),
                          'Pair p':prob,'Pair enabled':passed})
    predictions['Vote'] = predictions[names].mean(axis=1)
    predictions['Actual up'] = (label.loc[ix]>0).astype(float)
    return states,pair,predictions,pd.DataFrame(folds)


def ledger(p, r, w, cfg, carry=None, multiplier=1.):
    """Use t targets at t+1 close, earn t+1 to t+2. Rebalance in USD."""
    dates = p.index[FIRST+2:]
    returns = r.loc[dates].to_numpy()
    weights = w.to_numpy()
    if len(weights)!=len(dates) or not w.index.equals(p.index[FIRST:-2]) or not w.columns.equals(p.columns):
        raise ValueError('Targets are misaligned with the execution calendar.')
    if not np.isfinite(weights).all() or np.max(np.abs(weights).sum(1))>cfg.ceiling+1e-8:
        raise ValueError('Exposure limit or numeric check failed.')
    usd_base = np.array([s in FX and BOOKS[s].usd_base for s in p])
    security = np.array([s not in FX for s in p])
    holidays = (dates-p.index[FIRST+1:-1]).days.to_numpy()
    annual = np.zeros_like(weights) if carry is None else carry.loc[w.index].fillna(0).to_numpy()/100
    rate = multiplier*(cfg.fee+cfg.half_spread+cfg.slip)/10000
    costs = []; prev = np.zeros(len(p.columns))
    for i,(wt,ret) in enumerate(zip(weights,returns)):
        turn = np.abs(wt-prev).sum()
        gross = wt@ret
        short = -np.minimum(wt[security],0).sum()
        financing = (wt@annual[i] - short*cfg.borrow/100)*holidays[i]/365
        held = wt*np.where(usd_base,1.,1.+ret)
        if i==len(weights)-1:
            turn += np.abs(held).sum()
        cost = turn*rate
        net = gross+financing-cost
        if not np.isfinite(net) or net<=-1:
            raise ValueError('The strategy exhausted its equity or encountered invalid data.')
        prev = held/(1+net)
        costs.append([gross,financing,turn,cost,net])
    return pd.DataFrame(costs,index=dates,columns=['Price','Financing','Turnover','Cost','Net'])


def minimum_variance(x):
    """Long-only allocation across varying strategies, with covariance shrinkage."""
    valid = np.flatnonzero(x.std(axis=0)>1e-7)
    n = len(valid)
    if n<3:
        return np.full(x.shape[1],1/x.shape[1])
    cov = np.cov(x[:,valid],rowvar=False)*252
    cov = .7*cov+.3*np.diag(np.diag(cov))
    cov /= max(np.trace(cov),1e-12)
    equal = np.full(n,1/n)
    result = minimize(lambda u:u@cov@u+.025*np.sum((u-equal)**2),equal,
        method='SLSQP',bounds=[(0,.40)]*n,constraints={'type':'eq','fun':lambda u:u.sum()-1},
        options={'ftol':1e-9})
    if not result.success:
        raise ValueError('Portfolio optimization did not converge.')
    out = np.zeros(x.shape[1]); out[valid] = result.x
    return out


def combine(net, states):
    """Rebalance using only settled sleeve results, never the pending two labels."""
    minvar,select = [],[]
    n = net.shape[1]
    for i,prob in enumerate(states['High volatility'].values):
        if i%21==0:
            # decision i comes two sessions before return i
            stop = max(0,i-1)
            recent = net.iloc[max(0,stop-126):stop].values
            opt = np.full(n,1/n)
            choice = opt.copy()
            if len(recent)>=63:
                opt = minimum_variance(recent)
                score = recent.mean(0)/np.maximum(recent.std(0),.0005)*np.sqrt(252)
                active = (recent.std(0)>1e-7)&(score>0)
                choice = np.zeros(n)
                if active.any():
                    eligible = np.where(active,score,-np.inf).argsort()[::-1][:2]
                    eligible = eligible[active[eligible]]
                    choice[eligible] = 1/len(eligible)
        minvar.append(opt)
        select.append(choice*(1-.75*prob))
    return tuple(pd.DataFrame(u,index=states.index,columns=net.columns) for u in (minvar,select))


def deflated_sharpe(x, trials):
    """Approximate DSR assuming independent trials. Uses daily, unannualized inputs."""
    y = np.asarray(x,float)
    n = len(trials)
    if n<2 or len(y)<30 or y.std(ddof=1)<1e-10:
        return np.nan
    euler = .5772156649
    benchmark = np.std(trials,ddof=1)*((1-euler)*norm.ppf(1-1/n)+euler*norm.ppf(1-1/(n*math.e)))
    sr = y.mean()/y.std(ddof=1)
    var = 1-skew(y,bias=False)*sr+(kurtosis(y,fisher=False,bias=False)-1)*sr**2/4
    return norm.cdf((sr-benchmark)*math.sqrt((len(y)-1)/var)) if var>0 else np.nan


def overfit(returns):
    """CSCV on fixed out-of-sample series. Six chronological blocks, 20 splits."""
    z = returns.loc[:,returns.std()>1e-8].to_numpy()
    if z.shape[1]<3 or len(z)<120:
        return np.nan,0
    blocks = np.array_split(np.arange(len(z)),6)
    ranks_oos = []
    for fit in itertools.combinations(range(6),3):
        ix = np.concatenate([blocks[j] for j in fit])
        train,other = z[ix],np.delete(z,ix,axis=0)
        if np.any(train.std(0)<1e-9) or np.any(other.std(0)<1e-9):
            continue
        j = int(np.argmax(train.mean(0)/train.std(0)))
        ranks_oos.append(rankdata(other.mean(0)/other.std(0))[j]/(z.shape[1]+1))
    return (float(np.mean(np.array(ranks_oos)<=.5)),len(ranks_oos)) if ranks_oos else (np.nan,0)


def stats(net, stress, ledgers):
    scores = net.mean()/net.std().replace(0,np.nan)
    trials = scores.drop(BENCH).dropna().to_numpy()
    out = []
    for s,x in net.items():
        eq = (1+x).cumprod()
        loss = x[x<=x.quantile(.05)]
        out.append({'Strategy':s,'Net return':eq.iloc[-1]-1,'Max drawdown':(eq/eq.cummax().clip(lower=1)-1).min(),
            'Sharpe':scores[s]*np.sqrt(252),'Double cost':(1+stress[s]).prod()-1,
            'Volatility':x.std()*np.sqrt(252),'Daily ES 5%':loss.mean(),
            'Turnover':ledgers[s].Turnover.sum(),'Cost sum':ledgers[s].Cost.sum(),
            'DSR':deflated_sharpe(x,trials) if s!=BENCH else np.nan})
    return pd.DataFrame(out).set_index('Strategy').sort_values('Sharpe',ascending=False)


def evaluate(prices, volumes=None, cfg=Settings(), facts=None):
    if not all(math.isfinite(x) and x>=0 for x in vars(cfg).values()) or not (
            0<cfg.ceiling<=1 and 0<cfg.target<=1 and .5<cfg.threshold<1 and cfg.refit>=21
            and .35<cfg.entry<4 and 0<cfg.pair_p<=.10 and cfg.borrow<=100):
        raise ValueError('Review the risk and model settings.')
    p,v = aligned(prices,volumes)
    r = usd_returns(p)
    extra = factors_asof(facts,p)
    carry = extra.get('carry_pct')
    states,pair,pred,folds = out_of_sample(p,r,cfg)
    ix = states.index
    main,peer = p.columns[:2]
    score,raw = factor_rank(p,v,extra)
    zero = pd.DataFrame(0.,index=ix,columns=p.columns)
    vol = r[main].rolling(21).std().loc[ix]*np.sqrt(252)
    exposure = (cfg.target/vol.clip(lower=1e-6)).clip(upper=cfg.ceiling)
    trend = np.sign((p[main].rolling(15).mean()-p[main].rolling(60).mean()).loc[ix])
    z = ((p[main]-p[main].rolling(20).mean())/p[main].rolling(20).std().replace(0,np.nan)).loc[ix].fillna(0)
    reverse = -np.sign(z)*(z.abs()>1)
    regime = (states.Uptrend-states.Downtrend)+states.Range*reverse
    prob = pred.Vote
    vote = np.sign(prob-.5)*((prob-.5).abs()>=cfg.threshold-.5)
    targets = {}
    for s,signal in [('Trend',trend),('Reversion',reverse),('Regime',regime),('ML vote',vote)]:
        w = zero.copy()
        w[main] = exposure*signal
        targets[s] = w
    w = zero.copy()
    w[main] = pair.Signal
    w[peer] = -pair.Signal*pair.Hedge
    targets['Pairs'] = scale(w,exposure)
    # Cross-sectional scores updated every 5 decision rows.
    rank_w = score.loc[ix].sub(score.loc[ix].mean(1),axis=0)
    rank_w = rank_w.div(rank_w.abs().sum(1).clip(lower=1e-10),axis=0)
    targets['Factor rank'] = (cfg.ceiling*rank_w.iloc[::5]).reindex(ix).ffill()
    targets[BENCH] = zero+cfg.ceiling/len(p.columns)
    ledgers = {s:ledger(p,r,w,cfg,carry) for s,w in targets.items()}
    samples = pd.DataFrame({s:ledgers[s].Net for s in SLEEVES})
    low,sel = combine(samples,states)
    for s,alloc in [('Risk blend',low),('Adaptive selector',sel)]:
        targets[s] = sum(targets[t].mul(alloc[t],axis=0) for t in SLEEVES)
        ledgers[s] = ledger(p,r,targets[s],cfg,carry)
    net = pd.DataFrame({s:l.Net for s,l in ledgers.items()})
    stress = pd.DataFrame({s:ledger(p,r,w,cfg,carry,2).Net for s,w in targets.items()})
    table = stats(net,stress,ledgers)
    pbo,splits = overfit(samples)
    accuracy = pd.DataFrame([{'Model':s,'Directional accuracy':((pred[s]>=.5)==pred['Actual up']).mean(),
                       'Brier score':((pred[s]-pred['Actual up'])**2).mean()} for s in pred if s!='Actual up'])
    factors = pd.DataFrame({s:frame.loc[ix[-1]] for s,frame in raw.items()})
    factors['Score'] = score.loc[ix[-1]]
    return dict(net=net, stress=stress, scores=table, pnl=ledgers, targets=targets,
                states=states, pair=pair, predictions=pred, folds=folds, factors=factors,
                weights=low, selector=sel, pbo=pbo, splits=splits, accuracy=accuracy)


def stress_band(x, seed=47, count=1500, block=10):
    # Resample contiguous blocks to retain some short-run dependence.
    r = np.asarray(x)
    horizon = min(252,len(r))
    idx = np.random.default_rng(seed).integers(0,len(r)-block+1,(count,math.ceil(horizon/block)))
    sample = r[(idx[:,:,None]+np.arange(block)).reshape(count,-1)[:,:horizon]]
    paths = np.cumprod(1+sample,axis=1)-1
    return pd.DataFrame(np.quantile(paths,[.05,.50,.95],axis=0).T,
                        columns=['5th','Median','95th'],index=np.arange(1,horizon+1))


def sensitivities(p, horizon=63):
    """Contemporaneous USD return sensitivities, never used as advance signals."""
    r = usd_returns(p).iloc[-horizon:]
    pairs = [('USD/JPY','EWJ'),('USD/JPY','SPY'),('AUD/USD','CPER'),
             ('USD/CAD','USO'),('NZD/USD','DBA'),('AUD/USD','GLD'),('USD/JPY','GLD')]
    out = []
    for a,b in pairs:
        if a in r and b in r and r[b].std()>1e-8:
            out.append({'FX':a,'Fund':b,'Correlation':r[a].corr(r[b]),'Beta':r[a].cov(r[b])/r[b].var(),
                        'Observations':len(r)})
    return pd.DataFrame(out)

