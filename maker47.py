"""Deterministic, offline, single-instrument matching and risk simulator."""
from dataclasses import dataclass
from collections import deque
import math
import numpy as np
import pandas as pd
from markets47 import BOOKS


@dataclass(frozen=True)
class Limits:
    size: int = 1                 # number of default quote clips
    inventory: int = 5           # max clips
    gross_usd: float = 1500000
    loss_usd: float = 250.
    drawdown_usd: float = 350.
    latency: int = 1             # events from decision to first eligible print
    queue: float = .6            # fraction of displayed depth ahead at the touch
    gamma: float = .08
    fee_bps: float = .025
    fee_unit: float = 0.         # USD per native unit per side
    max_gap_ms: float = 2500.
    jump_ticks: float = 15.
    max_spread: int = 12
    quote_life: int = 8
    max_updates: int = 40        # accepted two-sided revisions per rolling second
    fixed_half: float = 1.5
    hedge: bool = True
    stop: bool = False


SCENARIOS = ('Normal session','Fast market','Thin book','Feed outage','Price jump')
TAPE = ['time','sequence','symbol','bid','ask','bid_size','ask_size','side','trade','size']
FILL_COLS = ['event','time','type','side','quantity','price','reference','fee_usd',
             'edge_usd','inventory','decision','markout_5_usd']


def sample_tape(symbol='USD/JPY', scenario=SCENARIOS[0], n=1500, seed=47):
    """One aggressor print followed by a new top of book at each event."""
    b = BOOKS[symbol]
    if scenario not in SCENARIOS:
        raise ValueError('Unknown scenario')
    rng = np.random.default_rng(seed)
    i = np.arange(n)
    dt = rng.integers(45,170,n)
    start = n//2
    if scenario=='Feed outage':
        dt[start] += 8000
    clock = pd.Timestamp('2025-05-14 13:30',tz='UTC')+pd.to_timedelta(dt.cumsum(),unit='ms')
    flow = np.sign(rng.normal(0,1,n)+.35*np.sin(i/23))
    reach = rng.geometric(.72,n)-1
    volume = (rng.integers(1,5,n)+reach)*b.unit
    depth = rng.integers(2,10,(n,2))
    spread = rng.choice([1,2,3,4], n, p=[.21,.41,.3,.08])
    impulse = rng.normal(0,.72,n)+flow*(.28+.28*reach)
    stress = (i>=start)&(i<start+n//4)
    if scenario=='Fast market':
        impulse[stress] *= 3.1
        spread[stress] += 3
    if scenario=='Thin book':
        depth[stress] = 1
        spread[stress] += 6
    if scenario=='Price jump':
        impulse[start] -= 45
    mid = round(b.reference/b.tick)+np.cumsum(impulse)
    bid = np.floor(mid-spread/2+.5)
    ask = bid+spread
    trade = np.where(flow>0,np.roll(ask,1)+reach,np.roll(bid,1)-reach)
    trade[0] = 0
    volume[0] = 0
    side = np.where(flow>0,'B','S')
    side[0] = '-'
    return pd.DataFrame(dict(time=clock,sequence=i+1,symbol=symbol,bid=(bid*b.tick).round(6),
                             ask=(ask*b.tick).round(6),bid_size=depth[:,0]*b.unit,
                             ask_size=depth[:,1]*b.unit,side=side,trade=(trade*b.tick).round(6),size=volume))


def check_tape(df, symbol):
    if set(df.columns)!=set(TAPE) or len(df.columns)!=len(TAPE):
        raise ValueError('Match the ten event template columns exactly.')
    if not 2<=len(df)<=50000 or not (df.symbol==symbol).all():
        raise ValueError('Use 2–50,000 rows for the selected instrument only.')
    d = df[TAPE].copy().reset_index(drop=True)
    d.time = pd.to_datetime(d.time, utc=True,format='mixed')
    if d.time.isna().any() or not d.time.is_monotonic_increasing:
        raise ValueError('Use ordered UTC event times.')
    nums = ['sequence','bid','ask','bid_size','ask_size','trade','size']
    d[nums] = d[nums].apply(pd.to_numeric,errors='raise')
    if not np.isfinite(d[nums]).all().all() or (d[nums]<0).any().any() or (d[nums]>1e16).any().any():
        raise ValueError('Event numbers must be finite and nonnegative.')
    if (d.bid>=d.ask).any() or (d[['bid','bid_size','ask_size']]<=0).any().any():
        raise ValueError('Empty, locked or crossed book. Correct the input before replay.')
    if (d.sequence.diff().iloc[1:]<=0).any() or (d[['sequence','bid_size','ask_size','size']]%1!=0).any().any():
        raise ValueError('Sequence must increase. Supply integer sequence numbers and quantities.')
    grid = d[['bid','ask','trade']]/BOOKS[symbol].tick
    if (np.abs(grid-grid.round())>1e-5).any().any():
        raise ValueError('Prices must lie on the selected tick grid.')
    printed = (d.trade>0)&(d['size']>0)&d.side.isin(['B','S'])
    empty = (d.trade==0)&(d['size']==0)&(d.side=='-')
    if not (printed|empty).all():
        raise ValueError('Use B or S for aggressor trades. Use - and zero price and size for book only.')
    return d


def run(tape, symbol='USD/JPY', limits=Limits(), adaptive=True):
    """At event i use prior resting quotes for print i, then observe BBO i and decide."""
    b, c = BOOKS[symbol], limits
    if not all(math.isfinite(x) and x>=0 for x in vars(c).values()) or min(
            c.loss_usd,c.drawdown_usd,c.max_gap_ms,c.max_updates,c.gamma,c.size,
            c.inventory,c.latency,c.quote_life,c.gross_usd,c.fixed_half,c.jump_ticks,c.max_spread)<=0:
        raise ValueError('Invalid risk or execution setting.')
    if any(int(x)!=x for x in (c.inventory,c.size,c.latency,c.quote_life,c.max_updates)) or c.queue>1 or c.size>c.inventory:
        raise ValueError('Use valid whole clip limits, latency and queue fraction.')
    d = check_tape(tape,symbol)
    tick = b.tick
    cap = c.inventory*b.unit
    qty = c.size*b.unit
    rows, fills, scheduled, outstanding = [], [], {}, {}
    updates, markouts = deque(), deque()
    q = 0
    edge = move = fees = sweep = peak = 0.
    killed = 'Manual stop' if c.stop else ''
    variance, intensity, deep, adverse = .60, .5, .15, 0.
    last = None
    cool = 0
    sent = 0
    epsilon = 1e-7

    def pnl():
        return edge+move+sweep-fees

    def record(kind, sign, amount, px, ref, trigger):
        nonlocal q, edge, fees, sweep
        dollars = sign*b.usd((ref-px)*amount*b.multiple,ref)
        cost = b.usd(px*amount*b.multiple,ref)*c.fee_bps/1e4+amount*c.fee_unit
        q += sign*amount
        fees += cost
        if kind=='Maker':
            edge += dollars
            markouts.append((i+5,len(fills),sign,amount,px))
        else:
            sweep += dollars
        fills.append([i,row.time,kind,'Buy' if sign>0 else 'Sell',amount,px,ref,
                      cost,dollars,q,trigger,np.nan])

    for i,row in enumerate(d.itertuples(index=False)):
        mid = (row.bid+row.ask)/2
        spread = (row.ask-row.bid)/tick
        now_ms = row.time.value//1_000_000
        dt = 0 if last is None else (row.time-last.time).total_seconds()*1000
        gap = last is not None and row.sequence!=last.sequence+1
        stale = dt>c.max_gap_ms or gap
        prior = mid if last is None else (last.ask+last.bid)/2
        step = (mid-prior)/tick
        # A gap invalidates queue priority and any in-flight instructions.
        if stale:
            outstanding.clear()
            scheduled.clear()
            markouts.clear()
        if i in scheduled:
            instructions = scheduled.pop(i)
            new = {}
            for sign,(p,amount,decision) in instructions.items():
                touch = last.bid if sign==1 else last.ask
                contra = last.ask if sign==1 else last.bid
                if sign*(p-contra)>=-epsilon*tick:
                    continue  # passive only, reject a crossing arrival
                old = outstanding.get(sign)
                if old and abs(old[0]-p)<epsilon*tick and i-old[3]<c.quote_life+c.latency:
                    new[sign] = old
                    continue
                at_touch = abs(touch-p)<epsilon*tick
                depth = last.bid_size if sign==1 else last.ask_size
                ahead = math.ceil(c.queue*depth) if at_touch else 0
                # A quote behind the touch needs a strict trade-through.
                if sign*(p-touch)<-epsilon*tick:
                    ahead = math.inf
                new[sign] = [p,amount,ahead,decision]
            outstanding = new
        outstanding = {s:o for s,o in outstanding.items() if i-o[3]<c.latency+c.quote_life}
        active_bid = outstanding.get(1,[np.nan])[0]
        active_ask = outstanding.get(-1,[np.nan])[0]
        before = len(fills)
        if not stale and not killed and last is not None and row.side!='-':
            sign = 1 if row.side=='S' else -1
            order = outstanding.get(sign)
            if order and sign*(order[0]-row.trade)>=-epsilon*tick:
                p,amount,ahead,decision = order
                through = sign*(p-row.trade)>epsilon*tick
                available = row.size if through else max(0,row.size-ahead)
                order[2] = max(0,ahead-row.size) if not through else 0
                money_cap = int(c.gross_usd/b.notional(1,prior))
                fill = int(min(amount,available,max(0,min(cap,money_cap)-sign*q)))
                if fill:
                    record('Maker',sign,fill,p,prior,decision)
                    order[1] -= fill
                if not order[1] or through:
                    outstanding.pop(sign,None)

        move += b.usd((mid-prior)*q*b.multiple,mid)
        while markouts and markouts[0][0]<=i:
            _,idx,sgn,amount,px = markouts.popleft()
            fills[idx][-1] = b.usd((mid-px)*sgn*amount*b.multiple,mid)
            adverse = .90*adverse+.10*np.clip(-sgn*(mid-px)/tick,0,8)
        variance = .95*variance+.05*min(100,step**2)
        printed = row.side!='-' and last is not None and not stale
        beyond = printed and ((last.bid-row.trade if row.side=='S' else row.trade-last.ask)>.5*tick)
        intensity = .97*intensity+.03*float(printed)
        deep = .97*deep+.03*float(beyond)
        k = float(np.clip(-math.log(max(.005,deep/max(intensity,.001))),.25,4.))
        peak = max(peak,pnl())
        if not killed:
            if pnl()<=-c.loss_usd:
                killed = 'Loss limit'
            elif peak-pnl()>=c.drawdown_usd:
                killed = 'Drawdown limit'
            elif b.notional(q,mid)>c.gross_usd+1e-6:
                killed = 'Notional limit'
        if stale or abs(step)>=c.jump_ticks or spread>c.max_spread+epsilon:
            cool = 6
        reason = killed or ('Sequence gap' if gap else 'Stale feed' if stale else
                            'Jump pause' if abs(step)>=c.jump_ticks else
                            'Wide market' if spread>c.max_spread+epsilon else
                            'Cooling down' if cool else '')
        cool = max(0,cool-1)
        if reason:
            outstanding.clear()
            scheduled.clear()
        # Only take displayed liquidity. Unfilled risk stays marked on the ledger.
        hedge = c.hedge and abs(q)>=.8*cap
        end = i==len(d)-1
        if q and not stale and (killed or end or (hedge and not reason)):
            target = 0 if killed or end else int(.35*cap)
            amount = min(abs(q)-target,row.bid_size if q>0 else row.ask_size)
            record('Stop' if killed else 'Close' if end else 'Hedge',
                   -1 if q>0 else 1,int(amount),row.bid if q>0 else row.ask,mid,i)
            outstanding.clear()
            scheduled.clear()
            if not killed and (pnl()<=-c.loss_usd or peak-pnl()>=c.drawdown_usd):
                killed = reason = 'Loss limit' if pnl()<=-c.loss_usd else 'Drawdown limit'
        if end:
            reason = reason or 'Session end'
        imbalance = (row.bid_size-row.ask_size)/(row.bid_size+row.ask_size)
        micro = mid+.5*tick*spread*imbalance
        risk = c.gamma*variance*min(12,c.quote_life+2)
        cost_ticks = (c.fee_bps*mid/1e4+c.fee_unit*(mid if b.usd_base else 1)/b.multiple)/tick
        reserve = mid
        half = c.fixed_half
        if adaptive:
            reserve = mid+.7*(micro-mid)-tick*risk*(q/b.unit)
            half = (.5*risk+math.log1p(c.gamma/k)/c.gamma+adverse*.5+cost_ticks
                    +.3*max(0,spread-2)+.4*(1-intensity))
        bid = min(row.ask-tick,math.floor(reserve/tick-half+epsilon)*tick)
        ask = max(row.bid+tick,math.ceil(reserve/tick+half-epsilon)*tick)
        usd_limit = int(c.gross_usd/b.notional(1,mid))
        instructions = {}
        for sign,p in ((1,bid),(-1,ask)):
            room = min(cap,usd_limit)-sign*q
            clip = min(qty,max(0,room))
            if adaptive and sign*q>0:
                clip = min(clip,max(1,int(qty*(1-abs(q)/cap))))
            if clip and p>0 and abs(p-mid)/tick<=50:
                instructions[sign] = (round(p,8),clip,i)
        while updates and now_ms-updates[0]>=1000:
            updates.popleft()
        if not reason and len(updates)>=c.max_updates:
            reason = 'Rate limit'
        if not reason and not instructions:
            reason = 'Size or price limit'
        if reason:
            instructions = {}
            if reason=='Size or price limit':
                outstanding.clear()
                scheduled.clear()
        elif i+c.latency<len(d):
            scheduled[i+c.latency] = instructions
            updates.append(now_ms)
            sent += 1
        else:
            instructions = {}
            reason = 'Run-off'
        rows.append((row.time,i,row.sequence,mid,micro,reserve,active_bid,active_ask,
                     instructions.get(1,(np.nan,))[0],instructions.get(-1,(np.nan,))[0],
                     q,b.notional(q,mid),pnl(),edge,move,sweep,fees,peak-pnl(),
                     reason or 'Quoting',imbalance,variance,intensity,k,adverse,half,
                     len(fills)-before,sent))
        last = row
    h = pd.DataFrame(rows,columns=['time','event','sequence','mid','microprice','reservation',
        'resting_bid','resting_ask','next_bid','next_ask','inventory','gross_usd','pnl_usd',
        'passive_edge','inventory_move','taker_edge','fees','drawdown','status','imbalance',
        'variance_ticks','print_rate','decay_k','adverse_ticks','half_ticks','fills','revisions'])
    return h,pd.DataFrame(fills,columns=FILL_COLS)


def summary(h,fills):
    maker = fills[fills.type=='Maker']
    end = h.iloc[-1]
    return {'Net USD':end.pnl_usd,'Max drawdown USD':h.drawdown.max(),
            'Maker fills':len(maker),'Fees USD':end.fees,'Max gross USD':h.gross_usd.max(),
            '5-event markout USD / fill':maker.markout_5_usd.mean(),
            'Ending units':end.inventory,'Quoted fraction':(h.resting_bid.notna()|h.resting_ask.notna()).mean()}


def challenge(tape,symbol,limits):
    """Paired tests. The configurations are fixed before either policy is evaluated."""
    from dataclasses import replace
    scenarios = {
        'As configured':limits,
        'Double fees':replace(limits,fee_bps=limits.fee_bps*2,fee_unit=limits.fee_unit*2),
        'Two extra events of delay':replace(limits,latency=limits.latency+2),
        'Full queue ahead':replace(limits,queue=1.),
        'Combined stress':replace(limits,queue=1.,latency=limits.latency+2,
                                  fee_bps=limits.fee_bps*2,fee_unit=limits.fee_unit*2),
    }
    results = []
    for label,cfg in scenarios.items():
        h,f=run(tape,symbol,cfg)
        fixed,ff=run(tape,symbol,cfg,False)
        a,b=summary(h,f),summary(fixed,ff)
        results.append({'Case':label, 'Adaptive USD':a['Net USD'], 'Fixed USD':b['Net USD'],
            'Difference USD':a['Net USD']-b['Net USD'], 'Adaptive DD':a['Max drawdown USD'],
            'Fixed DD':b['Max drawdown USD'],'Adaptive fills':a['Maker fills'],
            'Fixed fills':b['Maker fills'],'Adaptive end units':a['Ending units'],
            'Fixed end units':b['Ending units']})
    return pd.DataFrame(results).set_index('Case')
