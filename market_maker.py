import json
import math
from datetime import datetime, timezone
from urllib.request import Request, urlopen
import streamlit as st
import numpy as np
import pandas as pd
import plotly.graph_objects as go

PRODUCTS = {'BTC/USD':'BTC-USD','ETH/USD':'ETH-USD','SOL/USD':'SOL-USD'}

def normalize(rows, reverse=False):
    prices = {}
    for row in rows:
        p,q = float(row[0]),float(row[1])
        if math.isfinite(p) and math.isfinite(q) and p>0 and q>0:
            prices[p] = prices.get(p,0)+q
    return sorted(prices.items(), reverse=reverse)

def validate(bids, asks):
    if not bids or not asks or bids[0][0]>=asks[0][0]:
        raise ValueError('Empty or crossed order book')
    return bids, asks

@st.cache_data(ttl=5,max_entries=12,show_spinner=False)
def fetch_book(asset):
    url = 'https://api.exchange.coinbase.com/products/'+PRODUCTS[asset]+'/book?level=2'
    req = Request(url,headers={'User-Agent':'QuantSystems/2.0','Accept':'application/json'})
    with urlopen(req,timeout=10) as response:
        data=json.load(response)
    bids,asks=validate(normalize(data['bids'],True),normalize(data['asks']))
    return bids,asks,datetime.now(timezone.utc).isoformat(timespec='seconds'),str(data.get('sequence','Unknown'))

def synthetic(mid,spread,levels,seed):
    rng=np.random.default_rng(seed); half=mid*spread/20000
    return validate([(mid-half-i*half/2,float(q)) for i,q in enumerate(rng.uniform(.1,2,levels))],[(mid+half+i*half/2,float(q)) for i,q in enumerate(rng.uniform(.1,2,levels))])

def execution(rows, quantity, mid, side):
    remaining=quantity; notional=0.; filled=0.
    for price,size in rows:
        take=min(remaining,size); notional+=take*price; filled+=take; remaining-=take
        if remaining<=quantity*1e-12: break
    vwap=notional/filled if filled else None
    slippage=(vwap-mid)/mid*10000*(1 if side=='Buy' else -1) if filled else None
    return filled,vwap,slippage,notional

def order_book():
    st.title('Order Book & Liquidity')
    st.caption('Market microstructure · Read-only snapshots · No orders transmitted')
    mode=st.sidebar.radio('Data source',['Coinbase Exchange — live snapshot','Synthetic laboratory'],key='mm_mode')
    asset=st.sidebar.selectbox('Instrument',list(PRODUCTS),key='mm_asset')
    levels=st.sidebar.slider('Displayed depth levels per side',5,50,15,key='mm_levels')
    if mode.startswith('Coinbase'):
        if st.sidebar.button('Refresh order book',key='mm_refresh'): fetch_book.clear(asset)
        try:
            with st.spinner('Retrieving exchange snapshot…'): bids,asks,stamp,sequence=fetch_book(asset)
        except Exception as exc:
            st.error('Exchange snapshot unavailable. Retry or explicitly select Synthetic laboratory.')
            st.caption(type(exc).__name__); return
        st.caption(f'Coinbase Exchange · Retrieved UTC: {stamp} · Sequence: {sequence} · Manual refresh, not streaming')
    else:
        base={'BTC/USD':95000.,'ETH/USD':3500.,'SOL/USD':150.}[asset]
        mid=st.sidebar.number_input('Reference mid-price',min_value=.01,value=base,key='mm_mid_'+asset)
        spread=st.sidebar.slider('Spread (bps)',1,100,5,key='mm_spread')
        seed=st.sidebar.number_input('Random seed',min_value=0,max_value=1000000,value=42,key='mm_seed')
        bids,asks=synthetic(mid,spread,levels,seed)
        st.warning('Synthetic data — not exchange quotes.')
    bids,asks=bids[:levels],asks[:levels]
    bid,ask=bids[0][0],asks[0][0]; mid=(bid+ask)/2
    bsize=sum(q for p,q in bids); asize=sum(q for p,q in asks)
    imbalance=(bsize-asize)/(bsize+asize)
    micro=(ask*bids[0][1]+bid*asks[0][1])/(bids[0][1]+asks[0][1])
    for col,label,value in zip(st.columns(4),['Mid-price','Best bid','Best ask','Spread'],[f'${mid:,.4f}',f'${bid:,.4f}',f'${ask:,.4f}',f'{(ask-bid)/mid*10000:.3f} bps']): col.metric(label,value)
    for col,label,value in zip(st.columns(4),['Spread (USD)','Depth imbalance','Microprice','Displayed depth (USD)'],[f'${ask-bid:,.4f}',f'{imbalance:+.1%}',f'${micro:,.4f}',f'${sum(p*q for p,q in bids+asks):,.2f}']): col.metric(label,value)
    st.caption('Imbalance uses displayed base-asset sizes; microprice uses best-level sizes. Neither guarantees price direction.')
    fig=go.Figure(); frames=[]
    for col,rows,name,color in zip(st.columns(2),[bids,asks],['Bids','Asks'],['#36C99A','#F47D80']):
        df=pd.DataFrame(rows,columns=['Price (USD)','Size']); df['Cumulative size']=df.Size.cumsum(); df['Side']=name; frames.append(df)
        with col:
            st.subheader(name); st.dataframe(df.drop(columns='Side'),hide_index=True,use_container_width=True)
        plot=df.iloc[::-1] if name=='Bids' else df
        fig.add_scatter(x=plot['Price (USD)'],y=plot['Cumulative size'],name=name,line_color=color,fill='tozeroy',line_shape='hv')
    fig.update_layout(template='plotly_dark',title='Cumulative order book depth',xaxis_title='Price (USD)',yaxis_title='Base-asset units'); st.plotly_chart(fig,use_container_width=True)
    st.subheader('Hypothetical market order')
    side=st.radio('Side',['Buy','Sell'],horizontal=True,key='mm_side'); quantity=st.number_input('Quantity (base asset)',min_value=.000001,value=.01,format='%.6f',key='mm_qty')
    filled,vwap,slippage,notional=execution(asks if side=='Buy' else bids,quantity,mid,side)
    for col,label,value in zip(st.columns(4),['Estimated VWAP','Slippage vs mid','Filled quantity','Notional'],[f'${vwap:,.4f}',f'{slippage:.3f} bps',f'{filled:.6f}',f'${notional:,.2f}']): col.metric(label,value)
    if filled<quantity*(1-1e-12): st.warning('Insufficient displayed depth: partial fill estimate only.')
    st.caption('Static snapshot estimate; excludes fees, latency, cancellations and market impact beyond displayed depth. No order is placed.')
    export=pd.concat(frames,ignore_index=True); export['Instrument']=asset; export['Source']=mode; export['Retrieved UTC']=stamp if mode.startswith('Coinbase') else ''
    st.download_button('Download order book CSV',export.to_csv(index=False),file_name='order_book.csv',mime='text/csv')



def as_quotes(mid, inventory, gamma, variance, remaining, k):
    if mid<=0 or gamma<=0 or k<=0 or variance<0 or remaining<0:
        raise ValueError("Invalid quoting parameters")
    risk=gamma*variance*remaining
    reservation=mid-inventory*risk
    width=risk+2*math.log1p(gamma/k)/gamma
    # Passive-only approximation: constrain quotes to opposite sides of mid.
    tick=min(.01,mid/100)
    bid=max(tick,min(mid-tick,reservation-width/2))
    ask=max(mid+tick,reservation+width/2)
    return reservation,width,bid,ask

def simulate(mid=95000., capital=10000., steps=1000, spread=10., volatility=5., quantity=.01, fee=2., arrival=.25, limit=.1, seed=42, strategy="Fixed", gamma=.1, k=1., intensity=.5):
    """Synthetic discrete-time spot market; average-cost accounting, no shorting."""
    rng=np.random.default_rng(seed)
    cash=float(capital); inventory=cost_basis=realized=fees=0.; peak=capital
    history=[]; trades=[]
    for t in range(steps):
        if strategy == "AS":
            reservation, width, bid, ask = as_quotes(mid, inventory, gamma, (mid*volatility/10000)**2, steps-t, k)
        else:
            reservation=mid; width=mid*spread/10000
            bid=mid-width/2; ask=mid+width/2
        quote_mid=mid
        # Independent hypothetical incoming orders, random ordering within each step.
        for side in rng.permutation(['Buy','Sell']):
            prob=arrival
            if strategy in ("AS", "Fixed calibrated"):
                distance=max(0., mid-bid if side=='Buy' else ask-mid)
                prob=-math.expm1(-intensity*math.exp(-k*distance))
            if rng.random()>=prob: continue
            price=bid if side=='Buy' else ask
            rate=fee/10000
            if side=='Buy':
                q=min(quantity,max(0.,limit-inventory),max(0.,cash)/(price*(1+rate)))
            else: q=min(quantity,inventory)
            if q<=1e-12: continue
            charge=q*price*rate; fees+=charge
            if side=='Buy':
                cash-=q*price+charge; inventory+=q; cost_basis+=q*price+charge
            else:
                allocated=cost_basis*q/inventory
                cash+=q*price-charge; inventory-=q; cost_basis-=allocated
                realized+=q*price-charge-allocated
                if inventory<1e-12: inventory=cost_basis=0.
            trades.append(dict(Step=t+1,Side=side,Price=price,Quantity=q,Fee=charge,Cash=cash,Inventory=inventory,RealizedPnL=realized))
        mid*=math.exp(rng.normal(-.5*(volatility/10000)**2,volatility/10000))
        equity=cash+inventory*mid; unrealized=inventory*mid-cost_basis
        peak=max(peak,equity)
        history.append(dict(Step=t+1,Mid=mid,QuoteMid=quote_mid,Reservation=reservation,Spread=ask-bid,Bid=bid,Ask=ask,Cash=cash,Inventory=inventory,Equity=equity,RealizedPnL=realized,UnrealizedPnL=unrealized,PnL=equity-capital,Fees=fees,Drawdown=equity/peak-1))
    return pd.DataFrame(history),pd.DataFrame(trades,columns=['Step','Side','Price','Quantity','Fee','Cash','Inventory','RealizedPnL'])

def simulation_ui():
    st.header('Market-making simulation engine')
    st.warning('Synthetic spot market only. No exchange orders, historical replay or live fill predictions.')
    with st.form('mm3_settings'):
        a,b,c=st.columns(3)
        with a:
            asset=st.selectbox('Instrument',list(PRODUCTS))
            mid=st.number_input('Starting mid-price (USD)',min_value=.01,value=95000.)
            capital=st.number_input('Initial cash (USD)',min_value=1.,value=10000.)
            steps=st.slider('Simulation steps',100,10000,1000,100)
        with b:
            spread=st.number_input('Full quote spread (bps)',min_value=.1,max_value=1000.,value=10.)
            volatility=st.number_input('Price volatility per step (bps)',min_value=0.,max_value=500.,value=5.)
            arrival=st.slider('Fill opportunity probability per side / step',0.,1.,.25)
            fee=st.number_input('Fee per fill (bps)',min_value=0.,max_value=100.,value=2.)
        with c:
            quantity=st.number_input('Quote size (base units)',min_value=.000001,value=.01,format='%.6f')
            limit=st.number_input('Maximum inventory (base units)',min_value=.000001,value=.1,format='%.6f')
            seed=st.number_input('Random seed',min_value=0,max_value=1000000,value=42)
        run=st.form_submit_button('Run simulation')
    if run:
        h,t=simulate(mid,capital,steps,spread,volatility,quantity,fee,arrival,limit,seed)
        st.session_state['mm3_result']=(h,t,asset,capital)
    if 'mm3_result' not in st.session_state: return
    h,t,asset,capital=st.session_state['mm3_result']; last=h.iloc[-1]
    st.caption(f'Last completed run: {asset} | {len(h):,} synthetic steps | Starting cash ${capital:,.2f}. Instrument is a label; starting price is user-defined.')
    for col,label,value in zip(st.columns(4),['Ending equity','Net P&L','Maximum drawdown','Fills'],[f'${last.Equity:,.2f}',f'${last.PnL:+,.2f}',f'{h.Drawdown.min():.2%}',str(len(t))]): col.metric(label,value)
    for col,label,value in zip(st.columns(4),['Cash','Inventory','Realized P&L','Unrealized P&L'],[f'${last.Cash:,.2f}',f'{last.Inventory:.6f}',f'${last.RealizedPnL:+,.2f}',f'${last.UnrealizedPnL:+,.2f}']): col.metric(label,value)
    st.caption(f'Total fees: ${last.Fees:,.2f} (already included in P&L). Open inventory marked to mid, not liquidated.')
    for title,cols in [('Equity & capital',['Equity','Cash']),('Profit attribution',['PnL','RealizedPnL','UnrealizedPnL']),('Inventory',['Inventory']),('Drawdown',['Drawdown']),('Synthetic market price',['Mid'])]:
        fig=go.Figure()
        for name in cols: fig.add_scatter(x=h.Step,y=h[name],name=name,mode='lines')
        fig.update_layout(template='plotly_dark',title=title,xaxis_title='Simulation step',height=320)
        if title=='Drawdown': fig.update_yaxes(tickformat='.1%')
        st.plotly_chart(fig,use_container_width=True)
    st.subheader('Trade ledger'); st.dataframe(t,use_container_width=True,hide_index=True)
    st.download_button('Download trade ledger CSV',t.to_csv(index=False),'mm_trades.csv','text/csv')
    st.download_button('Download simulation history CSV',h.to_csv(index=False),'mm_history.csv','text/csv')
    st.info('Model assumptions: independent random fill opportunities, immediate execution at quotes, no queue priority, latency, adverse selection or market impact. Spot only, no borrowing. Results are not evidence of a profitable live strategy.')

def adaptive_ui():
    st.header('Avellaneda–Stoikov strategy laboratory')
    st.warning('Synthetic simulation only. No real orders or calibrated exchange fill probabilities.')
    st.latex(r'r=S-q\gamma\sigma^2\tau')
    st.latex(r'\delta=\gamma\sigma^2\tau+2\log(1+\gamma/k)/\gamma')
    st.caption('Time is measured in simulation steps; volatility is converted from bps per step into USD price variance. Quotes are constrained to remain passive relative to the mid-price.')
    with st.form('mm4_form'):
        a,b,c=st.columns(3)
        with a:
            mid=st.number_input('Initial mid (USD)',min_value=1.,value=95000.)
            capital=st.number_input('Initial cash',min_value=1.,value=10000.)
            steps=st.slider('Steps',100,5000,1000,100)
            vol=st.number_input('Volatility (bps per step)',min_value=0.,max_value=100.,value=5.)
        with b:
            gamma=st.number_input('Risk aversion (1/USD)',min_value=.000001,max_value=1.,value=.0001,format='%.6f')
            k=st.number_input('Arrival sensitivity (1/USD)',min_value=.000001,max_value=10.,value=.02,format='%.6f')
            intensity=st.number_input('Arrival intensity per side / step',min_value=0.,max_value=10.,value=.5)
            fee=st.number_input('Fee per fill (bps)',min_value=0.,max_value=100.,value=2.)
        with c:
            qty=st.number_input('Order size',min_value=.000001,value=.01,format='%.6f')
            limit=st.number_input('Inventory cap',min_value=.000001,value=.1,format='%.6f')
            spread=st.number_input('Fixed benchmark spread (bps)',min_value=.1,max_value=1000.,value=10.)
            seed=st.number_input('Seed',min_value=0,max_value=1000000,value=42)
        run=st.form_submit_button('Run strategy comparison')
    if run:
        args=dict(mid=mid,capital=capital,steps=steps,spread=spread,volatility=vol,quantity=qty,fee=fee,limit=limit,seed=seed,k=k,intensity=intensity)
        # Both strategies use the same distance-sensitive fill model and random seed.
        h,t=simulate(**args,strategy='AS',gamma=gamma)
        f,u=simulate(**args,strategy='Fixed calibrated')
        st.session_state['mm4_result']=(h,t,f,u)
    if 'mm4_result' not in st.session_state: return
    h,t,f,u=st.session_state['mm4_result']
    rows=[]
    for name,x,y in [('Adaptive',h,t),('Fixed spread',f,u)]:
        rows.append(dict(Strategy=name,Equity=x.Equity.iloc[-1],PnL=x.PnL.iloc[-1],MaxDrawdown=x.Drawdown.min(),Fees=x.Fees.iloc[-1],Fills=len(y),EndingInventory=x.Inventory.iloc[-1]))
    st.dataframe(pd.DataFrame(rows),hide_index=True,use_container_width=True)
    for title,cols in [('Equity comparison',['Equity']),('Inventory comparison',['Inventory']),('Quoted spread comparison (USD)',['Spread']),('Adaptive quotes (pre-fill)',['QuoteMid','Reservation','Bid','Ask'])]:
        fig=go.Figure()
        for name in cols:
            fig.add_scatter(x=h.Step,y=h[name],name='Adaptive '+name)
            if len(cols)==1: fig.add_scatter(x=f.Step,y=f[name],name='Fixed '+name)
        fig.update_layout(template='plotly_dark',title=title,height=340,xaxis_title='Step')
        st.plotly_chart(fig,use_container_width=True)
    st.caption('Fill probability = 1 − exp(−A exp(−k distance)). Both strategies share the same synthetic price path and random opportunities. Long-only cash and inventory constraints apply; open inventory is marked to mid.')
    st.download_button('Adaptive trade ledger CSV',t.to_csv(index=False),'adaptive_trades.csv','text/csv')
    st.download_button('Adaptive history CSV',h.to_csv(index=False),'adaptive_history.csv','text/csv')
    st.download_button('Fixed benchmark history CSV',f.to_csv(index=False),'fixed_history.csv','text/csv')

def risk_simulation(capital=10000., mid=95000., steps=1000, exposure=.3, loss=.03, drawdown=.05, breaker=30., volatility=5., shock=0., seed=42, emergency=False, strategy='AS', quantity=.01, fee=2., rebalance=True):
    """Long-only synthetic risk lab. Stops latch; inventory remains marked to market."""
    rng=np.random.default_rng(seed); cash=capital; inv=0.; peak=capital; halted=emergency; reason='Emergency stop' if emergency else ''; rows=[]; trades=[]; last_return=0.; fees=0.
    for t in range(steps):
        equity=cash+inv*mid; peak=max(peak,equity)
        if not halted and (equity<=capital*(1-loss) or equity<=peak*(1-drawdown)):
            halted=True; reason='Loss limit' if equity<=capital*(1-loss) else 'Drawdown limit'
        paused=abs(last_return)*10000>=breaker
        reservation,width,bid,ask=as_quotes(mid,inv,.0001,(mid*volatility/10000)**2,steps-t,.02) if strategy=='AS' else (mid,mid*.001,mid*.9995,mid*1.0005)
        rate=fee/10000
        def fill(side,q,price):
            nonlocal cash,inv,fees
            if q<=1e-12: return
            charge=q*price*rate; fees+=charge
            cash+=(-q*price-charge) if side=='Buy' else (q*price-charge)
            inv+=q if side=='Buy' else -q
            trades.append(dict(Step=t+1,Side=side,Quantity=q,Price=price,Fee=charge))
        if not halted and not paused:
            if rebalance and inv*mid>exposure*equity:
                # Marketable synthetic sale, with explicit 5 bps execution haircut.
                price=mid*.9995; q=min(inv,max(0.,(inv*mid-exposure*equity)/(mid-exposure*(mid-price*(1-rate))))); fill('Rebalance sell',q,price)
            for side,u in zip(('Buy','Sell'),rng.random(2)):
                price=bid if side=='Buy' else ask
                prob=-math.expm1(-.5*math.exp(-.02*abs(price-mid)))
                if u>=prob: continue
                equity=cash+inv*mid
                if side=='Buy':
                    # Account for mark-to-market equity change and fee in exposure constraint.
                    denom=mid-exposure*(mid-price*(1+rate))
                    q=min(quantity,max(0.,cash)/(price*(1+rate)),max(0.,exposure*equity-inv*mid)/denom)
                else: q=min(quantity,inv)
                fill(side,q,price)
        else: rng.random(2)
        ret=rng.normal(-.5*(volatility/10000)**2,volatility/10000)
        if t==steps//2: ret+=math.log1p(shock)
        old=mid; mid*=math.exp(ret); last_return=mid/old-1
        equity=cash+inv*mid; peak=max(peak,equity)
        if not halted and (equity<=capital*(1-loss) or equity<=peak*(1-drawdown)):
            halted=True; reason='Loss limit' if equity<=capital*(1-loss) else 'Drawdown limit'
        rows.append(dict(Step=t+1,Mid=mid,Equity=equity,Cash=cash,Inventory=inv,Exposure=inv*mid/equity,Drawdown=equity/peak-1,Fees=fees,Status='Stopped' if halted else ('Paused' if paused else 'Active'),Reason=reason))
    return pd.DataFrame(rows),pd.DataFrame(trades,columns=['Step','Side','Quantity','Price','Fee'])


def risk_ui():
    st.header('Inventory & risk control laboratory')
    st.warning('Synthetic research only. Stops block new fills; they do not liquidate inventory or guarantee a loss ceiling.')
    with st.form('mm5_risk'):
        a,b,c=st.columns(3)
        with a:
            capital=st.number_input('Initial capital (USD)',min_value=1.,value=10000.)
            mid=st.number_input('Initial price (USD)',min_value=1.,value=95000.)
            steps=st.slider('Simulation steps',100,5000,1000,100)
            strategy=st.selectbox('Strategy',['AS','Fixed'])
        with b:
            exposure=st.slider('Maximum position exposure (%)',1,100,30)/100
            loss=st.slider('Session loss limit (%)',1,50,3)/100
            drawdown=st.slider('Drawdown limit (%)',1,50,5)/100
            breaker=st.number_input('One-step volatility breaker (bps)',min_value=1.,value=30.)
        with c:
            volatility=st.number_input('Volatility (bps per step)',min_value=0.,max_value=100.,value=5.)
            shock=st.slider('Stress shock at midpoint (%)',-80,100,-10)/100
            seed=st.number_input('Random seed',min_value=0,value=42)
            rebalance=st.checkbox('Rebalance excess exposure',value=True)
            emergency=st.checkbox('Emergency stop from start')
        run=st.form_submit_button('Run baseline and stress test')
    if run:
        args=dict(capital=capital,mid=mid,steps=steps,exposure=exposure,loss=loss,drawdown=drawdown,breaker=breaker,volatility=volatility,seed=seed,emergency=emergency,strategy=strategy,rebalance=rebalance)
        st.session_state['mm5_result']=(risk_simulation(**args),risk_simulation(**args,shock=shock),capital,exposure)
    if 'mm5_result' not in st.session_state: return
    baseline,stress,capital,cap=st.session_state['mm5_result']; h,t=stress
    st.caption('Last completed run | 0.01 base units per quote; 2 bps fee per fill; 5 bps rebalancing haircut.')
    for col,label,val in zip(st.columns(4),['Stress P&L','Max drawdown','Peak exposure','Final status'],[f'${h.Equity.iloc[-1]-capital:+,.2f}',f'{h.Drawdown.min():.2%}',f'{h.Exposure.max():.2%}',h.Status.iloc[-1]]): col.metric(label,val)
    if h.Reason.iloc[-1]: st.warning(h.Reason.iloc[-1])
    for field in ['Equity','Exposure','Drawdown','Inventory','Mid']:
        fig=go.Figure()
        for name,frame in [('Baseline',baseline[0]),('Stress',h)]: fig.add_scatter(x=frame.Step,y=frame[field],name=name)
        if field=='Exposure': fig.add_hline(y=cap,line_dash='dash')
        if field in ('Exposure','Drawdown'): fig.update_yaxes(tickformat='.1%')
        fig.update_layout(template='plotly_dark',title=field,height=300); st.plotly_chart(fig,use_container_width=True)
    st.dataframe(h.Status.value_counts().rename('Steps'),use_container_width=True)
    st.dataframe(t,use_container_width=True)
    st.download_button('Risk history CSV',h.to_csv(index=False),'risk_history.csv','text/csv')
    st.download_button('Risk trades CSV',t.to_csv(index=False),'risk_trades.csv','text/csv')
    st.info('Exposure may exceed the cap after price moves. Rebalancing is hypothetical and only occurs when quoting is enabled. The circuit breaker pauses the next step after a large return. No live trading or continuous emergency control.')

def execution_simulation(steps=1000, mid=95000., capital=10000., quantity=.01, spread=10., maker_fee=2., taker_fee=5., latency=2, lifetime=10, queue=.02, flow=.015, volatility=5., impact=5., seed=42, liquidate=True):
    """Synthetic discrete-time queue model; no exchange orders."""
    rng=np.random.default_rng(seed)
    cash=capital; inv=0.; orders={}; trades=[]; events=[]; history=[]; submitted=0.; canceled=0.; peak=capital
    for t in range(steps):
        mid*=math.exp(rng.normal(-.5*(volatility/10000)**2,volatility/10000))
        for side in ('Buy','Sell'):
            o=orders.get(side)
            if o and (t-o['born']>=lifetime or (t>=o['active'] and ((side=='Buy' and o['price']>=mid) or (side=='Sell' and o['price']<=mid)))):
                canceled+=o['remaining']; events.append((t,side,'Cancel',o['remaining'])); del orders[side]; o=None
            if o is None:
                price=mid*(1+(-1 if side=='Buy' else 1)*spread/20000)
                q=min(quantity,cash/(price*(1+maker_fee/10000))) if side=='Buy' else min(quantity,inv)
                if q>1e-12:
                    o=dict(born=t,active=t+latency,price=price,remaining=q,queue=queue); orders[side]=o; submitted+=q; events.append((t,side,'Submit',q))
            if o is None or t<o['active']: continue
            # Synthetic aggressive flow declines with quote distance.
            distance=abs(o['price']/mid-1)*10000
            volume=rng.exponential(flow)*math.exp(-distance/10)
            ahead=min(volume,o['queue']); o['queue']-=ahead; volume-=ahead
            q=min(volume,o['remaining'],cash/(o['price']*(1+maker_fee/10000)) if side=='Buy' else inv)
            if q<=1e-12: continue
            p=o['price']; fee=q*p*maker_fee/10000; sign=1 if side=='Buy' else -1
            cash-=sign*q*p+fee; inv+=sign*q; o['remaining']-=q
            trades.append(dict(Step=t,Side=side,Quantity=q,Price=p,Fee=fee,Type='Maker',Mid=mid,Partial=o['remaining']>1e-12))
            if o['remaining']<=1e-12: del orders[side]
        equity=cash+inv*mid; peak=max(peak,equity)
        history.append(dict(Step=t,Mid=mid,Cash=cash,Inventory=inv,Equity=equity,Drawdown=equity/peak-1))
    for side,o in orders.items():
        canceled+=o['remaining']; events.append((steps,side,'Cancel at end',o['remaining']))
    if liquidate and inv>1e-12:
        p=mid*(1-min(.99,(spread/2+impact*inv/quantity)/10000)); fee=inv*p*taker_fee/10000
        trades.append(dict(Step=steps-1,Side='Sell',Quantity=inv,Price=p,Fee=fee,Type='Taker',Mid=mid,Partial=False)); cash+=inv*p-fee; inv=0.
        peak=max(peak,cash); history[-1].update(Cash=cash,Inventory=0.,Equity=cash,Drawdown=cash/peak-1)
    h=pd.DataFrame(history); tr=pd.DataFrame(trades,columns=['Step','Side','Quantity','Price','Fee','Type','Mid','Partial'])
    if not tr.empty:
        future=tr.Step.map(lambda t:h.Mid.iloc[min(int(t)+5,steps-1)])
        tr['Markout USD']=np.where(tr.Side=='Buy',1,-1)*(future-tr.Price)*tr.Quantity
        tr.loc[tr.Step+5>=steps,'Markout USD']=np.nan
    return h,tr,pd.DataFrame(events,columns=['Step','Side','Event','Quantity']),submitted,canceled


def execution_ui():
    st.header('Order execution & transaction costs')
    st.caption('Synthetic queue and flow model; not calibrated to exchange order flow. Separate from earlier risk laboratory.')
    with st.form('mm6_execution'):
        a,b,c=st.columns(3)
        with a:
            capital=st.number_input('Capital USD',min_value=1.,value=10000.)
            mid=st.number_input('Starting price USD',min_value=1.,value=95000.)
            quantity=st.number_input('Quote size',min_value=.000001,value=.01,format='%.6f')
            steps=st.slider('Steps',100,5000,1000,100)
        with b:
            spread=st.slider('Full spread (bps)',1,100,10)
            maker_fee=st.number_input('Maker fee (bps)',min_value=0.,value=2.)
            taker_fee=st.number_input('Taker fee (bps)',min_value=0.,value=5.)
            latency=st.slider('Activation latency (steps)',0,20,2)
            lifetime=st.slider('Quote lifetime (steps)',21,100,30)
        with c:
            queue=st.number_input('Queue ahead (base units)',min_value=0.,value=.02,format='%.6f')
            flow=st.number_input('Mean aggressive flow',min_value=0.,value=.015,format='%.6f')
            volatility=st.slider('Volatility (bps/step)',0,100,5)
            impact=st.number_input('Liquidation impact (bps per quote size)',min_value=0.,value=5.)
            seed=st.number_input('Seed',min_value=0,value=42)
            liquidate=st.checkbox('Liquidate inventory at end',value=True)
        run=st.form_submit_button('Run execution simulation')
    if run:
        st.session_state['mm6_result']=(execution_simulation(steps,mid,capital,quantity,spread,maker_fee,taker_fee,latency,lifetime,queue,flow,volatility,impact,seed,liquidate),capital)
    if 'mm6_result' not in st.session_state: return
    (h,tr,events,submitted,canceled),capital=st.session_state['mm6_result']
    maker=tr[tr.Type=='Maker']; filled=maker.Quantity.sum(); fees=tr.Fee.sum()
    for col,label,value in zip(st.columns(4),['Net P&L','Fees','Maker quantity fill rate','Max drawdown'],[f'${h.Equity.iloc[-1]-capital:+,.2f}',f'${fees:,.2f}',f'{filled/submitted:.1%}' if submitted else 'N/A',f'{h.Drawdown.min():.2%}']): col.metric(label,value)
    st.caption(f'Submitted quantity: {submitted:.6f} | Canceled: {canceled:.6f} | Partial fill events: {int(maker.Partial.sum())}')
    for field in ['Equity','Inventory','Drawdown','Mid']:
        fig=go.Figure(go.Scatter(x=h.Step,y=h[field])); fig.update_layout(template='plotly_dark',title=field,height=300); st.plotly_chart(fig,use_container_width=True)
    if 'Markout USD' in maker:
        st.metric('Maker five-step markout (gross USD)',f'{maker["Markout USD"].sum(min_count=1):,.2f}')
    st.dataframe(tr,use_container_width=True); st.dataframe(events,use_container_width=True)
    for label,frame in [('Execution trades',tr),('Order events',events),('Equity history',h)]: st.download_button(label+' CSV',frame.to_csv(index=False),label.replace(' ','_')+'.csv','text/csv')
    st.info('Passive quotes crossing the synthetic mid are canceled at activation or later. Queue depletion and flow are hypothetical; terminal liquidation uses a linear impact haircut. No live execution.')


@st.cache_data(ttl=900,show_spinner=False)
def historical_prices(asset, period, interval):
    import yfinance as yf
    d=yf.Ticker(PRODUCTS[asset]).history(period=period,interval=interval,auto_adjust=False)
    d=d[['Open','High','Low','Close','Volume']].dropna().sort_index()
    d=d[~d.index.duplicated()]
    # Exclude the potentially incomplete final candle.
    return d.iloc[:-1]


def historical_sim(d, strategy='Fixed', spread=20., capital=10000., order_fraction=.02, fee=5., exposure=.3, gamma=.0001, k=.02, penetration=2., bars_per_year=365):
    d=d[['Open','High','Low','Close']].astype(float).sort_index()
    if len(d)<3 or not np.isfinite(d.values).all() or (d.values<=0).any() or (d.High<d[['Open','Close','Low']].max(axis=1)).any() or (d.Low>d[['Open','Close']].min(axis=1)).any(): raise ValueError('Invalid or insufficient OHLC data')
    vol=d.Close.diff().rolling(20,min_periods=2).std().shift(1).fillna(0)
    cash=capital; inv=0.; fees=0.; trades=[]; rows=[]
    for i,(t,b) in enumerate(d.iterrows()):
        if i:
            mid=float(d.Close.iloc[i-1]); eq=cash+inv*mid
            if strategy=='AS': _,_,bid,ask=as_quotes(mid,inv,gamma,float(vol.iloc[i])**2,1.,k)
            else: bid=mid*(1-spread/20000); ask=mid*(1+spread/20000)
            # Quotes decided before this candle. Sell only inventory already held.
            size=capital*order_fraction/mid
            buy=max(0.,min(size,cash/(bid*(1+fee/10000)),(exposure*eq-inv*mid)/mid))
            sell=min(size,inv)
            # Ambiguous candles touching both quotes: skip rather than assume sequence.
            hit_b=b.Low<bid*(1-penetration/10000); hit_a=b.High>ask*(1+penetration/10000)
            if hit_b and hit_a: pass
            elif hit_b and buy>0:
                f=buy*bid*fee/10000; cash-=buy*bid+f; inv+=buy; fees+=f; trades.append((t,'Buy',bid,buy,f))
            elif hit_a and sell>0:
                f=sell*ask*fee/10000; cash+=sell*ask-f; inv-=sell; fees+=f; trades.append((t,'Sell',ask,sell,f))
        rows.append((t,cash+inv*b.Close,cash,inv,capital*b.Close/d.Close.iloc[0],fees))
    h=pd.DataFrame(rows,columns=['Time','Equity','Cash','Inventory','Buy & hold','Fees']).set_index('Time'); h['Drawdown']=h.Equity/h.Equity.cummax()-1
    r=h.Equity.pct_change().dropna(); sd=r.std(); downside=np.sqrt(np.mean(np.minimum(r,0)**2));
    metrics={'Return %':100*(h.Equity.iloc[-1]/capital-1),'Max drawdown %':-100*h.Drawdown.min(),'Sharpe':r.mean()/sd*np.sqrt(bars_per_year) if sd>0 else np.nan,'Sortino':r.mean()/downside*np.sqrt(bars_per_year) if downside>0 else np.nan,'Fees':fees,'Fills':len(trades)}
    return h,pd.DataFrame(trades,columns=['Time','Side','Price','Quantity','Fee']),metrics


def historical_ui():
    st.header('Historical backtesting'); st.warning('OHLC replay with hypothetical passive fills, not actual exchange execution. Dual-touch candles are skipped; no queue or latency model. Open inventory is marked to market, not liquidated.')
    a,b,c=st.columns(3); asset=a.selectbox('Asset',list(PRODUCTS),key='h7asset'); interval=b.selectbox('Candle interval',['1d','1h']); period=c.selectbox('History',['1mo','3mo','6mo','1y'] if interval=='1h' else ['3mo','6mo','1y','2y'])
    a,b,c=st.columns(3); capital=a.number_input('Capital USD',100.,1000000.,10000.); fee=b.number_input('Fee per fill (bps)',0.,100.,5.); exposure=c.slider('Target exposure cap %',5,100,30)/100
    a,b,c=st.columns(3); spread=a.number_input('Fixed spread bps',1.,500.,20.); gamma=b.number_input('AS risk aversion',.000001,.1,.0001,format='%.6f'); k=c.number_input('AS arrival sensitivity',.0001,10.,.02,format='%.4f')
    a,b,c=st.columns(3); fraction=a.slider('Order size (% initial capital)',1,20,2)/100; penetration=b.number_input('Required price penetration bps',0.,100.,2.); split=c.slider('Training share %',50,85,70)/100
    if not st.button('Run historical backtest',key='h7run'): return
    try:
        d=historical_prices(asset,period,interval); n=int(len(d)*split)
        if min(n,len(d)-n)<25: raise ValueError('Need at least 25 candles in each split')
        kwargs=dict(capital=capital,fee=fee,exposure=exposure,gamma=gamma,k=k,order_fraction=fraction,penetration=penetration,bars_per_year=365*(24 if interval=='1h' else 1))
        candidates=sorted(set([spread/2,spread,spread*2])); scores=[]
        for s in candidates:
            _,_,m=historical_sim(d.iloc[:n],spread=s,**kwargs); scores.append({'Spread bps':s,**m})
        best=max(scores,key=lambda m:m['Return %'])['Spread bps']; st.subheader('Training sensitivity'); st.dataframe(pd.DataFrame(scores)); st.caption(f'Selected fixed spread: {best:g} bps by training return only. Test begins with fresh cash and inventory.')
        fig=go.Figure(); summary=[]
        for strategy in ['Fixed','AS']:
            h,tr,m=historical_sim(d.iloc[n:],strategy=strategy,spread=best,**kwargs); summary.append({'Strategy':strategy,**m}); fig.add_scatter(x=h.index,y=h.Equity,name=strategy); st.download_button(strategy+' test trades CSV',tr.to_csv(index=False),strategy+'_trades.csv'); st.download_button(strategy+' test history CSV',h.to_csv(),strategy+'_history.csv')
        fig.add_scatter(x=h.index,y=h['Buy & hold'],name='Buy & hold (no fees)'); fig.update_layout(template='plotly_dark',title='Out-of-sample equity'); st.plotly_chart(fig,use_container_width=True); st.dataframe(pd.DataFrame(summary)); st.line_chart(h.Drawdown); st.caption('Drawdown chart: AS strategy. Sharpe and Sortino use zero risk-free rate and nominal calendar annualization; undefined ratios are blank. Exposure cap restricts new buys, not price-driven increases. AS parameters are user-selected, not calibrated.')
    except Exception as e: st.error(f'Backtest unavailable: {e}')


def ml_features(d):
    c=d.Close.astype(float); r=np.log(c).diff()
    x=pd.DataFrame({'return_1':r,'return_5':np.log(c/c.shift(5)), 'vol_10':r.rolling(10).std(), 'vol_20':r.rolling(20).std(), 'trend':c/c.rolling(20).mean()-1,'range':(d.High-d.Low)/c,'volume_change':np.log1p(d.Volume).diff()},index=d.index)
    x['future_return']=r.shift(-1)
    return x.replace([np.inf,-np.inf],np.nan).dropna()


def ml_predictions(d,split=.7):
    from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.metrics import accuracy_score,brier_score_loss,mean_absolute_error
    x=ml_features(d); n=int(len(x)*split); train=x.iloc[:n]; test=x.iloc[n:]
    if min(len(train),len(test))<30: raise ValueError('Need at least 30 usable observations in each partition')
    cols=x.columns[:-1]; y=(train.future_return>0).astype(int); actual=(test.future_return>0).astype(int)
    if y.nunique()<2: raise ValueError('Training needs both up and non-up returns')
    rf=RandomForestClassifier(n_estimators=150,min_samples_leaf=5,random_state=42,n_jobs=1)
    lr=make_pipeline(StandardScaler(),LogisticRegression(max_iter=1000)); vr=RandomForestRegressor(n_estimators=150,min_samples_leaf=5,random_state=42,n_jobs=1)
    rf.fit(train[cols],y); lr.fit(train[cols],y); vr.fit(train[cols],train.future_return.abs())
    p=test.copy(); p['RF probability']=rf.predict_proba(test[cols])[:,1]; p['Logistic probability']=lr.predict_proba(test[cols])[:,1]; p['Forecast absolute return']=vr.predict(test[cols]); p['Regime']=np.where(p.trend>.01,'Bullish',np.where(p.trend<-.01,'Bearish','Sideways'))
    metrics=[]
    for name,prob in [('Random forest',p['RF probability']),('Logistic',p['Logistic probability']),('Training base rate',np.full(len(p),y.mean()))]:
        metrics.append({'Model':name,'Accuracy':accuracy_score(actual,np.asarray(prob)>=.5),'Brier loss':brier_score_loss(actual,prob)})
    vm={'RF absolute return MAE':mean_absolute_error(p.future_return.abs(),p['Forecast absolute return']),'Training mean MAE':mean_absolute_error(p.future_return.abs(),np.full(len(p),train.future_return.abs().mean()))}
    return p,pd.DataFrame(metrics),pd.Series(rf.feature_importances_,index=cols).sort_values(ascending=False),vm


def ml_replay(d,p,capital=10000.,spread=20.,fee=5.,exposure=.3,adaptive=True):
    cash=capital; inv=0.; rows=[]; trades=[]
    for t,row in p.iterrows():
        i=d.index.get_loc(t); mid=float(d.Close.iloc[i]); b=d.iloc[i+1]; eq=cash+inv*mid
        width=float(np.clip(max(spread, row['Forecast absolute return']*10000*0.5),spread,500)) if adaptive else spread
        skew=(row['RF probability']-.5)*width*.5 if adaptive else 0.
        bid=mid*(1+(-width/2+skew)/10000); ask=mid*(1+(width/2+skew)/10000)
        buy=max(0.,min(capital*.02/mid,cash/(bid*(1+fee/10000)),(exposure*eq-inv*mid)/mid)); sell=min(capital*.02/mid,inv)
        hb=b.Low<bid*(1-2/10000); ha=b.High>ask*(1+2/10000)
        if hb and not ha and buy>0:
            f=buy*bid*fee/10000; cash-=buy*bid+f; inv+=buy; trades.append((d.index[i+1],'Buy',bid,buy,f))
        elif ha and not hb and sell>0:
            f=sell*ask*fee/10000; cash+=sell*ask-f; inv-=sell; trades.append((d.index[i+1],'Sell',ask,sell,f))
        rows.append((d.index[i+1],cash+inv*b.Close,cash,inv,width))
    h=pd.DataFrame(rows,columns=['Time','Equity','Cash','Inventory','Spread bps']).set_index('Time'); h['Drawdown']=h.Equity/np.maximum(capital,h.Equity.cummax())-1
    return h,pd.DataFrame(trades,columns=['Time','Side','Price','Quantity','Fee'])


def ml_ui():
    st.header('Adaptive & machine learning'); st.warning('Research only. Models predict next-bar direction and absolute return (a volatility proxy), not actual fills. Candle replay skips dual-touch bars.')
    a,b,c=st.columns(3); asset=a.selectbox('ML asset',list(PRODUCTS)); interval=b.selectbox('ML interval',['1d','1h']); period=c.selectbox('ML history',['6mo','1y'] if interval=='1h' else ['1y','2y']); split=st.slider('ML training share %',50,85,70)/100
    a,b,c=st.columns(3); capital=a.number_input('ML capital',100.,1000000.,10000.); spread=b.number_input('ML minimum spread bps',1.,500.,20.); fee=c.number_input('ML fee bps',0.,100.,5.)
    if st.button('Train and evaluate',key='ml8run'):
        try:
            d=historical_prices(asset,period,interval); p,m,importance,vm=ml_predictions(d,split); st.session_state['ml8result']=(d,p,m,importance,vm,capital,spread,fee,asset,interval)
        except Exception as e: st.session_state.pop('ml8result',None); st.error(str(e))
    if 'ml8result' not in st.session_state: return
    d,p,m,importance,vm,capital,spread,fee,asset,interval=st.session_state['ml8result']; st.caption(f'Last run: {asset}, {interval}; {len(p)} holdout predictions. Retrain to apply changed inputs.')
    st.dataframe(m); st.write(vm); st.bar_chart(importance); st.line_chart(p[['RF probability','Logistic probability']]); st.line_chart(p[['Forecast absolute return']]); st.dataframe(p[['Regime','RF probability','Forecast absolute return']].tail(20))
    fig=go.Figure(); summary=[]
    for adaptive in [False,True]:
        h,tr=ml_replay(d,p,capital,spread,fee,adaptive=adaptive); name='ML adaptive' if adaptive else 'Fixed'; fig.add_scatter(x=h.index,y=h.Equity,name=name); summary.append({'Strategy':name,'Return %':100*(h.Equity.iloc[-1]/capital-1),'Drawdown %':-100*h.Drawdown.min(),'Fees':tr.Fee.sum(),'Fills':len(tr)}); st.download_button(name+' ledger',tr.to_csv(index=False),name+'_ml8.csv',key=name+'ml8')
    fig.update_layout(template='plotly_dark'); st.plotly_chart(fig,use_container_width=True); st.dataframe(pd.DataFrame(summary)); st.download_button('Holdout predictions CSV',p.to_csv(),'ml8_predictions.csv'); st.caption('Chronological holdout, frozen models; no tuning on test data. Exposure target 30%, order size 2% of initial capital, no shorting, open inventory marked to market. Regime is a trend rule, not a learned classifier.')


def paper_step(account, bids, asks, sequence, stamp, cfg):
    """Snapshot paper execution: old quotes only, opposite displayed liquidity only."""
    import copy
    a=copy.deepcopy(account)
    if str(sequence)==a.get('sequence'): return a
    bid,ask=bids[0][0],asks[0][0]; mid=(bid+ask)/2
    a['sequence']=str(sequence); a['stamp']=stamp
    eq=a['cash']+a['inventory']*mid; a['peak']=max(a['peak'],eq)
    def risk():
        equity=a['cash']+a['inventory']*mid
        a['peak']=max(a['peak'],equity)
        if equity<=a['initial']*(1-cfg['loss']/100) or equity<=a['peak']*(1-cfg['drawdown']/100):
            a['running']=False; a['reason']='Loss or drawdown stop'; a['orders']=[]
        return equity
    risk()
    if a['running']:
        for order in list(a['orders']):
            side=order['side']; price=order['price']; qty=order['quantity']; fee_rate=cfg['fee']/10000
            rows=asks if side=='Buy' else bids
            eligible=[(p,q) for p,q in rows if (p<=price if side=='Buy' else p>=price)]
            eq=risk()
            if not a['running']: break
            if side=='Buy': qty=min(qty,a['cash']/(price*(1+fee_rate)),max(0,(eq*cfg['exposure']/100-a['inventory']*mid)/mid))
            else: qty=min(qty,a['inventory'])
            qty=min(qty,sum(q for p,q in eligible))
            if qty<=1e-12: continue
            fee=qty*price*fee_rate
            if side=='Buy':
                a['cash']-=qty*price+fee; a['inventory']+=qty; a['basis']+=qty*price+fee
            else:
                basis=a['basis']*qty/a['inventory']; a['basis']-=basis; a['inventory']-=qty; a['cash']+=qty*price-fee; a['realized']+=qty*price-fee-basis
            a['fees']+=fee; a['trades'].append(dict(Time=stamp,Side=side,Price=price,Quantity=qty,Fee=fee,Sequence=str(sequence)))
        a['orders']=[]  # cancel/requote every distinct snapshot
        eq=risk()
        if a['running']:
            width=cfg['spread']; b=mid*(1-width/20000); s=mid*(1+width/20000)
            if cfg['strategy']=='Avellaneda–Stoikov':
                _,_,b,s=as_quotes(mid,a['inventory'],cfg['gamma'],(mid*cfg['vol']/10000)**2, cfg['horizon'],cfg['k'])
            if cfg['strategy']=='ML assisted':
                signal=cfg['signal']; width=min(500.,max(width,signal['absolute_return']*5000)); skew=(signal['up_probability']-.5)*width*.5
                b=mid*(1+(-width/2+skew)/10000); s=mid*(1+(width/2+skew)/10000)
            b=min(b,bid); s=max(s,ask)
            qty=cfg['size']/mid
            buy=min(qty,a['cash']/(b*(1+cfg['fee']/10000)),max(0,(eq*cfg['exposure']/100-a['inventory']*mid)/mid))
            sell=min(qty,a['inventory'])
            for side,p,q in [('Buy',b,buy),('Sell',s,sell)]:
                if q>1e-12: a['orders'].append(dict(side=side,price=p,quantity=q))
    a['mid']=mid; a['history'].append(dict(Time=stamp,Equity=a['cash']+a['inventory']*mid,Cash=a['cash'],Inventory=a['inventory'],Mid=mid))
    return a


def paper_account(capital,asset):
    return dict(initial=capital,asset=asset,cash=capital,inventory=0.,basis=0.,realized=0.,fees=0.,peak=capital,running=False,reason='Paused',orders=[],trades=[],history=[],sequence=None,mid=None)


def paper_ui():
    st.header('Paper trading workstation')
    st.warning('Virtual funds only. Manual Coinbase snapshots; no exchange orders, background trading or guaranteed fills. Quotes are simulated at their limit price only if a later snapshot crosses them.')
    key='mm9_account'
    if key not in st.session_state:
        asset=st.selectbox('Paper instrument',list(PRODUCTS),key='mm9asset'); capital=st.number_input('Virtual starting cash',100.,1000000.,10000.,key='mm9capital')
        if st.button('Create paper account'): st.session_state[key]=paper_account(capital,asset); st.rerun()
        return
    a=st.session_state[key]; st.caption('Account: '+a['asset']+' · Session-local history; export before logout or restart.')
    with st.expander('Strategy and risk settings',expanded=True):
        strategy=st.selectbox('Paper strategy',['Fixed spread','Avellaneda–Stoikov','ML assisted']); c,d,e=st.columns(3)
        spread=c.number_input('Paper spread bps',1.,500.,20.); size=d.number_input('Order notional USD',1.,100000.,100.); fee=e.number_input('Simulated fee bps',0.,100.,5.)
        exposure=c.slider('Exposure cap %',1,100,30); loss=d.slider('Session loss stop %',1,50,3); drawdown=e.slider('Drawdown stop %',1,50,5)
        gamma=.0001; vol=5.; horizon=100; k=.02
        if strategy=='Avellaneda–Stoikov':
            gamma=c.number_input('Paper gamma',.000001,.1,.0001,format='%.6f'); vol=d.number_input('Assumed volatility bps/step',0.,100.,5.); horizon=e.number_input('Assumed remaining steps',1,10000,100); k=c.number_input('Paper arrival sensitivity',.001,10.,.02,format='%.3f')
    signal=None
    if strategy=='ML assisted':
        st.caption('ML signal from completed daily candles; refresh before advancing.')
        if st.button('Refresh ML signal'):
            try:
                data=historical_prices(a['asset'],'1y','1d')
                signal=latest_ml_signal(data)
                st.session_state['mm10_signal']=(a['asset'],signal)
            except Exception as exc: st.session_state.pop('mm10_signal',None); st.error(str(exc))
        saved=st.session_state.get('mm10_signal')
        if saved and saved[0]==a['asset']: signal=saved[1]; st.write(signal)
    cfg=dict(signal=signal,strategy=strategy,spread=spread,size=size,fee=fee,exposure=exposure,loss=loss,drawdown=drawdown,gamma=gamma,vol=vol,horizon=horizon,k=k)
    c,d,e=st.columns(3)
    if c.button('Start / resume',disabled=a['running'] or a['reason']=='Loss or drawdown stop'):
        a['running']=True; a['reason']='Running'; a['orders']=[]
    if d.button('Pause & cancel quotes'):
        a['running']=False; a['orders']=[]
        if a['reason']!='Loss or drawdown stop': a['reason']='Paused'
    if e.button('Fetch snapshot / advance'):
        try:
            fetch_book.clear(a['asset']); bids,asks,stamp,seq=fetch_book(a['asset'])
            if seq=='Unknown': raise ValueError('Missing exchange sequence')
            if strategy=='ML assisted' and not signal: raise ValueError('Refresh ML signal first')
            a=paper_step(a,bids,asks,seq,stamp,cfg)
        except Exception as exc:
            a['running']=False; a['orders']=[]
            if a['reason']!='Loss or drawdown stop': a['reason']='Data failure — paused'
            st.error('Snapshot failed; quotes cancelled. '+str(exc))
    st.session_state[key]=a
    mid=a['mid'] or 0.; eq=a['cash']+a['inventory']*mid
    st.write('Status: '+a['reason']); st.caption('Last snapshot: '+a.get('stamp','None'))
    for col,label,value in zip(st.columns(4),['Equity','Cash','Inventory','Net P&L'],[f'${eq:,.2f}',f'${a["cash"]:,.2f}',f'{a["inventory"]:.6f}',f'${eq-a["initial"]:+,.2f}']): col.metric(label,value)
    for col,label,value in zip(st.columns(3),['Realized P&L','Unrealized P&L','Fees'],[a['realized'],a['inventory']*mid-a['basis'],a['fees']]): col.metric(label,f'${value:,.2f}')
    st.subheader('Pending simulated quotes'); st.dataframe(pd.DataFrame(a['orders']))
    if a['history']:
        h=pd.DataFrame(a['history']); st.line_chart(h.set_index('Time')[['Equity','Cash']]); st.download_button('Export account history',h.to_csv(index=False),'paper_history.csv')
    st.subheader('Trade ledger'); tr=pd.DataFrame(a['trades']); st.dataframe(tr); st.download_button('Export trade ledger',tr.to_csv(index=False),'paper_trades.csv')
    st.caption('Exposure limits restrict new buys, not market-driven exposure increases. Stops cancel quotes but do not liquidate inventory. Changes to settings apply at the next snapshot.')
    if st.checkbox('Confirm reset: erase virtual account and history') and st.button('Reset paper account'):
        del st.session_state[key]; st.rerun()


def latest_ml_signal(d):
    from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
    x=ml_features(d); cols=x.columns[:-1]; y=(x.future_return>0).astype(int)
    if len(x)<60 or y.nunique()<2: raise ValueError('Insufficient ML training data')
    c=d.Close.astype(float); r=np.log(c).diff()
    last=pd.DataFrame([dict(return_1=r.iloc[-1],return_5=np.log(c.iloc[-1]/c.iloc[-6]),vol_10=r.tail(10).std(),vol_20=r.tail(20).std(),trend=c.iloc[-1]/c.tail(20).mean()-1,range=(d.High.iloc[-1]-d.Low.iloc[-1])/c.iloc[-1],volume_change=np.log1p(d.Volume).diff().iloc[-1])])[cols]
    if not np.isfinite(last.to_numpy()).all(): raise ValueError('Invalid latest features')
    rf=RandomForestClassifier(n_estimators=100,min_samples_leaf=5,random_state=42).fit(x[cols],y)
    vr=RandomForestRegressor(n_estimators=100,min_samples_leaf=5,random_state=42).fit(x[cols],x.future_return.abs())
    return dict(up_probability=float(rf.predict_proba(last)[0,1]),absolute_return=float(vr.predict(last)[0]),as_of=str(d.index[-1]))


def command_center():
    st.header('Command center')
    st.caption('Research and paper trading · No exchange orders')
    a=st.session_state.get('mm9_account')
    if a:
        equity=a['cash']+a['inventory']*(a['mid'] or 0)
        for col,label,value in zip(st.columns(4),['Equity','Net P&L','Drawdown','Status'],[f'${equity:,.2f}',f'${equity-a["initial"]:+,.2f}',f'{100*(1-equity/a["peak"]):.2f}%',a['reason']]): col.metric(label,value)
        if a['history']: st.line_chart(pd.DataFrame(a['history']).set_index('Time')['Equity'])
    else: st.info('Create a virtual account in Paper trading to populate portfolio analytics.')
    asset=st.selectbox('Market diagnostics',list(PRODUCTS),key='mm10_asset')
    if st.button('Check public market feed'):
        try:
            b,s,t,seq=fetch_book(asset); mid=(b[0][0]+s[0][0])/2
            st.success('Valid uncrossed snapshot received')
            st.write({'Retrieved UTC':t,'Sequence':seq,'Mid':mid,'Spread bps':(s[0][0]-b[0][0])/mid*10000,'Bid levels':len(b),'Ask levels':len(s)})
        except Exception as exc: st.error('Feed unavailable: '+str(exc))
    st.subheader('Research workflow')
    st.write('Market data → strategy research → historical validation → execution and risk → paper trading.')


def recovery_payload(a):
    # Restore balances only; never trust uploaded order or execution state.
    return json.dumps({'version':1,'account':a},allow_nan=False,indent=2)


def restore_account(raw):
    d=json.loads(raw)
    if d['version']!=1: raise ValueError('Unsupported backup version')
    a=d['account']; asset=a['asset']
    if asset not in PRODUCTS: raise ValueError('Unknown asset')
    out=paper_account(float(a['initial']),asset)
    for k in ['initial','cash','inventory','basis','realized','fees','peak']:
        v=float(a[k])
        if not math.isfinite(v) or (k!='realized' and v<0): raise ValueError('Invalid balance: '+k)
        out[k]=v
    if out['initial']<=0 or out['peak']<out['initial']: raise ValueError('Invalid capital or peak')
    out['mid']=None if a['mid'] is None else float(a['mid'])
    if out['mid'] is not None and (not math.isfinite(out['mid']) or out['mid']<=0): raise ValueError('Invalid mark')
    if out['inventory']>0 and out['mid'] is None: raise ValueError('Missing inventory mark')
    if not math.isclose(out['cash']+out['basis'],out['initial']+out['realized'],rel_tol=1e-8,abs_tol=1e-6): raise ValueError('Accounting mismatch')
    for k in ['history','trades']:
        if not isinstance(a[k],list) or len(a[k])>100000 or any(not isinstance(r,dict) for r in a[k]): raise ValueError('Invalid ledger')
        out[k]=a[k]
    out['reason']='Loss or drawdown stop' if a.get('reason')=='Loss or drawdown stop' else 'Restored — paused'
    return out


def recovery_ui():
    st.header('Account backup & recovery')
    st.caption('Local JSON backup; not a database. Restored accounts are paused and all pending orders are cancelled. Uploaded ledger history is user-supplied, not independently verified.')
    a=st.session_state.get('mm9_account')
    if a: st.download_button('Download account backup',recovery_payload(a),'mm_account.json','application/json')
    f=st.file_uploader('Restore account JSON',type=['json'],key='mm10_restore')
    if f and st.checkbox('Replace current virtual account',key='mm10_confirm') and st.button('Restore paused account'):
        try:
            if f.size>10000000: raise ValueError('Backup too large')
            st.session_state['mm9_account']=restore_account(f.getvalue()); st.success('Account restored in paused state')
        except Exception as exc: st.error(str(exc))


def main():
    st.title('Market Maker | V10.0 Professional')
    page=st.sidebar.radio('Market Maker workspace',['Command center','Account backup & recovery','Order book & liquidity','Trading simulation','Avellaneda–Stoikov','Inventory & risk','Execution & costs','Historical backtesting','Adaptive & machine learning','Paper trading'],key='mm3_page')
    if page=='Command center': command_center()
    elif page=='Account backup & recovery': recovery_ui()
    elif page=='Paper trading': paper_ui()
    elif page=='Adaptive & machine learning': ml_ui()
    elif page=='Historical backtesting': historical_ui()
    elif page=='Execution & costs': execution_ui()
    elif page=='Inventory & risk': risk_ui()
    elif page=='Avellaneda–Stoikov': adaptive_ui()
    elif page=='Trading simulation': simulation_ui()
    else: order_book()

if __name__=='__main__': main()
