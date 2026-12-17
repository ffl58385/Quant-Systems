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


def institutional_ui():
    st.header('Institutional trading workstation')
    st.caption('MARKET MICROSTRUCTURE / EXECUTION / RISK • Read-only research')
    a,b,c=st.columns([1,1,1])
    asset=a.selectbox('Instrument',list(PRODUCTS),key='desk_asset')
    mode=b.selectbox('Feed',['Synthetic demonstration','Coinbase snapshot'],key='desk_mode')
    if c.button('Refresh snapshot',key='desk_refresh'): fetch_book.clear()
    try:
        if mode=='Coinbase snapshot': bids,asks,stamp,seq=fetch_book(asset)
        else:
            bids,asks=synthetic({'BTC/USD':95000.,'ETH/USD':3500.,'SOL/USD':150.}[asset],5,40,42); stamp='Synthetic'; seq='Demo'
    except Exception as exc:
        st.error('Market feed unavailable: '+str(exc)); return
    mid=(bids[0][0]+asks[0][0])/2
    bb,aa=bids[0][0],asks[0][0]
    depth_b=sum(q for _,q in bids[:20]); depth_a=sum(q for _,q in asks[:20])
    st.caption(f'{mode} | Retrieved: {stamp} | Sequence: {seq} | Manual refresh')
    for col,(name,val) in zip(st.columns(5),[('Mid',f'${mid:,.2f}'),('Bid',f'{bb:,.2f}'),('Ask',f'{aa:,.2f}'),('Spread',f'{(aa-bb)/mid*10000:.2f} bps'),('Depth imbalance',f'{(depth_b-depth_a)/(depth_b+depth_a):+.1%}')]): col.metric(name,val)
    def style(fig,height=330):
        fig.update_layout(template='plotly_dark',paper_bgcolor='#0b1420',plot_bgcolor='#0b1420',height=height,margin=dict(l=12,r=12,t=35,b=15),font=dict(size=11,color='#c7d5e3'),legend=dict(orientation='h'),hovermode='closest',title_font=dict(size=14))
        fig.update_xaxes(gridcolor='#26394b',zerolinecolor='#26394b')
        fig.update_yaxes(gridcolor='#26394b',zerolinecolor='#26394b')
        return fig
    left,right=st.columns([1,1])
    with left:
        st.subheader('01 / Liquidity depth')
        fig=go.Figure()
        for rows,name,color in [(bids,'Bid','#28c9a0'),(asks,'Ask','#f47780')]:
            p,q=zip(*rows[:40]); fig.add_scatter(x=p,y=np.cumsum(q),name=name,line=dict(color=color),fill='tozeroy',mode='lines')
        st.plotly_chart(style(fig),use_container_width=True)
    with right:
        st.subheader('02 / Order book ladder')
        ladder=pd.DataFrame({'Bid size':[q for p,q in bids[:15]],'Bid':[p for p,q in bids[:15]],'Ask':[p for p,q in asks[:15]],'Ask size':[q for p,q in asks[:15]]})
        st.dataframe(ladder.style.format('{:,.4f}',na_rep='—').set_properties(subset=['Bid','Bid size'],**{'color':'#168b70'}).set_properties(subset=['Ask','Ask size'],**{'color':'#d85b69'}).background_gradient(subset=['Bid size'],cmap='Greens').background_gradient(subset=['Ask size'],cmap='Reds'),hide_index=True,use_container_width=True,height=330)
    left,right=st.columns(2)
    with left:
        st.subheader('03 / Execution cost surface')
        quantities=np.geomspace(.001,max(.002,min(depth_a,depth_b)),25)
        fee=np.linspace(0,20,20)
        costs=[]
        for q in quantities:
            filled,_,slip,_=execution(asks,q,mid,'Buy'); costs.append(slip if filled>=q*(1-1e-9) else np.nan)
        z=np.asarray(costs)[None,:]+fee[:,None]
        fig=go.Figure(go.Surface(x=quantities,y=fee,z=z,colorscale='Viridis',colorbar=dict(title='bps')))
        fig.update_layout(scene=dict(xaxis_title='Quantity',yaxis_title='Fee (bps)',zaxis_title='Cost (bps)'))
        st.plotly_chart(style(fig,380),use_container_width=True)
        st.caption('Snapshot-based buy slippage plus hypothetical fee; not an implied volatility surface.')
    with right:
        st.subheader('04 / Illustrative volatility surface')
        strikes=np.linspace(.7,1.3,35); days=np.array([7,14,30,60,90,180,365]); x,y=np.meshgrid(strikes,days)
        z=100*(.45+.35*(np.log(x)**2)-.12*np.log(x)+.08*np.exp(-y/45))
        fig=go.Figure(go.Surface(x=x,y=y,z=z,colorscale='Viridis',colorbar=dict(title='IV %')))
        fig.update_layout(scene=dict(xaxis_title='Strike / spot',yaxis_title='Days',zaxis_title='IV %'))
        st.plotly_chart(style(fig,380),use_container_width=True)
        st.caption('Synthetic smile and term structure; not exchange option quotes or calibrated implied volatility.')
    st.subheader('05 / Global market session clock')
    from zoneinfo import ZoneInfo
    cities=[('New York',40.71,-74.0,'America/New_York'),('London',51.5,-.12,'Europe/London'),('Tokyo',35.68,139.69,'Asia/Tokyo'),('Singapore',1.35,103.82,'Asia/Singapore'),('Chicago',41.88,-87.63,'America/Chicago')]
    now=datetime.now(timezone.utc)
    fig=go.Figure(go.Scattergeo(lat=[r[1] for r in cities],lon=[r[2] for r in cities],text=[r[0]+' • '+now.astimezone(ZoneInfo(r[3])).strftime('%H:%M %Z') for r in cities],mode='markers+text',textposition='top center',marker=dict(size=9,color='#28c9a0')))
    fig.update_geos(showland=True,landcolor='#20364a',showocean=True,oceancolor='#0b1420',bgcolor='#0b1420',showcountries=True,countrycolor='#415467')
    st.plotly_chart(style(fig,330),use_container_width=True)
    st.caption('Local clocks at financial centers; not live capital flows or exchange opening status. Crypto trades around the clock.')
    st.subheader('06 / Virtual portfolio')
    account=st.session_state.get('mm9_account')
    if account and account.get('mid') is not None:
        equity=account['cash']+account['inventory']*account['mid']
        for col,(label,value) in zip(st.columns(4),[('Account',account['asset']),('Equity',f'${equity:,.2f}'),('Cash',f'${account["cash"]:,.2f}'),('Inventory',f'{account["inventory"]:.6f}')]): col.metric(label,value)
        st.caption('Last paper account mark; not updated by this read-only workstation.')
        if account.get('trades'): st.dataframe(pd.DataFrame(account['trades']).tail(20),use_container_width=True)
    else: st.info('Initialize and advance a virtual account in Paper trading to see account analytics here.')


def option_greeks(s,k,t,r,q,v,side):
    if min(s,k,t,v)<=0: raise ValueError('Positive spot, strike, time and volatility required')
    cdf=lambda x: .5*(1+math.erf(x/math.sqrt(2)))
    d1=(math.log(s/k)+(r-q+v*v/2)*t)/(v*math.sqrt(t)); d2=d1-v*math.sqrt(t)
    pdf=math.exp(-d1*d1/2)/math.sqrt(2*math.pi); a=math.exp(-q*t); b=math.exp(-r*t)
    sign=1 if side=='Call' else -1
    price=sign*(s*a*cdf(sign*d1)-k*b*cdf(sign*d2))
    delta=sign*a*cdf(sign*d1); gamma=a*pdf/(s*v*math.sqrt(t)); vega=s*a*pdf*math.sqrt(t)/100
    theta=(-s*a*pdf*v/(2*math.sqrt(t))-sign*r*k*b*cdf(sign*d2)+sign*q*s*a*cdf(sign*d1))/365
    rho=sign*k*t*b*cdf(sign*d2)/100
    return price,delta,gamma,vega,theta,rho

@st.cache_data(ttl=300,show_spinner=False)
def derivatives_data(symbol,count):
    import yfinance as yf
    ticker=yf.Ticker(symbol); hist=ticker.history(period='5d',auto_adjust=False)
    spot=float(hist['Close'].dropna().iloc[-1]); stamp=str(hist.index[-1]); frames=[]; errors=[]
    for expiry in ticker.options[:count]:
        try:
            chain=ticker.option_chain(expiry)
            for side,raw in [('Call',chain.calls),('Put',chain.puts)]:
                d=raw.copy(); d['side']=side; d['expiry']=expiry; frames.append(d)
        except Exception as exc: errors.append(f'{expiry}: {exc}')
    if not frames: raise ValueError('No options chains returned')
    return spot,stamp,pd.concat(frames,ignore_index=True),errors

def derivatives_ui():
    st.header('Derivatives intelligence | Options & volatility')
    st.caption('Yahoo Finance listed US equity / ETF options. Crypto exposure via ETF options, not direct crypto options. Quotes may be delayed or stale.')
    c=st.columns(4); symbol=c[0].text_input('Ticker','IBIT',key='mm12_symbol').strip().upper(); count=c[1].slider('Expirations',1,12,5); rate=c[2].number_input('Risk-free rate (%)',-5.,25.,4.); div=c[3].number_input('Dividend yield (%)',0.,30.,0.)
    if st.button('Load options chains',key='mm12_load'):
        try: st.session_state['mm12_data']=(symbol,count,derivatives_data(symbol,count))
        except Exception as exc: st.session_state.pop('mm12_data',None); st.error(f'Options data unavailable: {exc}')
    saved=st.session_state.get('mm12_data')
    if not saved or saved[:2]!=(symbol,count): st.info('Load a chain to begin.'); return
    spot,stamp,d,errors=saved[2]; d=d.copy()
    if not np.isfinite(spot) or spot<=0: st.error('Invalid underlying price'); return
    for e in errors: st.warning(e)
    st.caption(f'{symbol} underlying close: {spot:,.2f} | {stamp} | Provider-reported IV; not independently calibrated.')
    for col in ['strike','bid','ask','impliedVolatility','volume','openInterest']:
        d[col]=pd.to_numeric(d.get(col,pd.Series(np.nan,index=d.index)),errors='coerce')
    d['days']=(pd.to_datetime(d.expiry)-pd.Timestamp(datetime.now(timezone.utc).date())).dt.days
    d['moneyness']=d.strike/spot; d['mid']=(d.bid+d.ask)/2
    d['spread_pct']=np.where((d.bid>0)&(d.ask>=d.bid),100*(d.ask-d.bid)/d.mid,np.nan)
    side=st.radio('Option side',['Call','Put'],horizontal=True,key='mm12_side')
    valid=d[(d.side==side)&(d.days>0)&(d.strike>0)&(d.impliedVolatility>.001)&(d.impliedVolatility<=5)&(d.bid>0)&(d.ask>=d.bid)].copy()
    valid=valid[valid.moneyness.between(.5,1.5)]
    if valid.empty: st.warning('No usable two-sided quotes with valid IV.'); return
    valid['IV %']=valid.impliedVolatility*100
    metrics=valid.apply(lambda row: option_greeks(spot,row.strike,row.days/365,rate/100,div/100,row.impliedVolatility,side),axis=1,result_type='expand'); metrics.columns=['Model price','Delta','Gamma','Vega / 1pp','Theta / day','Rho / 1pp']; valid=pd.concat([valid,metrics],axis=1)
    st.subheader('Observed implied volatility — 3D')
    fig=go.Figure(go.Scatter3d(x=valid.moneyness,y=valid.days,z=valid['IV %'],mode='markers',marker=dict(size=4,color=valid['IV %'],colorscale='Viridis',showscale=True)))
    for _,g in valid.groupby('expiry'):
        g=g.sort_values('moneyness'); fig.add_trace(go.Scatter3d(x=g.moneyness,y=g.days,z=g['IV %'],mode='lines',showlegend=False,line=dict(width=2)))
    fig.update_layout(template='plotly_dark',height=500,scene=dict(xaxis_title='Strike / spot',yaxis_title='Days',zaxis_title='IV %'),showlegend=False); st.plotly_chart(fig,use_container_width=True)
    st.caption('Observed strike curves only; no invented quotes or interpolation between expirations.')
    a,b=st.columns(2)
    with a:
        fig=go.Figure()
        for e,g in valid.groupby('expiry'):
            g=g.sort_values('strike'); fig.add_scatter(x=g.strike,y=g['IV %'],name=e,mode='lines+markers')
        fig.update_layout(title='Volatility smile / skew',xaxis_title='Strike',yaxis_title='IV %',template='plotly_dark'); st.plotly_chart(fig,use_container_width=True)
    with b:
        atm=valid.assign(distance=abs(valid.moneyness-1)).sort_values('distance').groupby('expiry').head(1).sort_values('days')
        fig=go.Figure(go.Scatter(x=atm.days,y=atm['IV %'],mode='lines+markers',text=atm.strike)); fig.update_layout(title='Nearest-to-ATM term structure',xaxis_title='Days',yaxis_title='IV %',template='plotly_dark'); st.plotly_chart(fig,use_container_width=True)
    expiry=st.selectbox('Inspect expiration',sorted(valid.expiry.unique()),key='mm12_expiry'); selected=valid[valid.expiry==expiry].sort_values('strike')
    fig=go.Figure(); fig.add_bar(x=selected.strike,y=selected.openInterest,name='Open interest'); fig.add_bar(x=selected.strike,y=selected.volume,name='Volume'); fig.update_layout(template='plotly_dark',title='Reported options activity',barmode='group'); st.plotly_chart(fig,use_container_width=True)
    st.dataframe(selected[['strike','bid','ask','spread_pct','IV %','volume','openInterest','Model price','Delta','Gamma','Vega / 1pp','Theta / day','Rho / 1pp']],use_container_width=True,hide_index=True)
    st.caption('European Black–Scholes estimates per underlying share; American exercise and discrete dividends are not modeled. Missing volume/open interest is not zero.')
    st.download_button('Export filtered chain',valid.to_csv(index=False),'options_research.csv','text/csv',key='mm12_export')


GLOBAL_ASSETS = {'Equities':{'S&P 500':'^GSPC','Nasdaq 100':'^NDX','Dow Jones':'^DJI','FTSE 100':'^FTSE','DAX':'^GDAXI','CAC 40':'^FCHI','Nikkei 225':'^N225','Hang Seng':'^HSI','Shanghai':'000001.SS'},'FX':{'EUR/USD':'EURUSD=X','GBP/USD':'GBPUSD=X','USD/JPY':'JPY=X','USD index':'DX-Y.NYB'},'Commodities':{'Gold futures':'GC=F','Silver futures':'SI=F','WTI futures':'CL=F','Brent futures':'BZ=F'},'Crypto':{'Bitcoin':'BTC-USD','Ethereum':'ETH-USD','Solana':'SOL-USD'},'Rates & risk':{'US 10Y yield':'^TNX','US 30Y yield':'^TYX','VIX':'^VIX'}}

@st.cache_data(ttl=300,show_spinner=False)
def global_data(symbols,period):
    import yfinance as yf
    raw=yf.download(list(symbols),period=period,interval='1d',auto_adjust=True,progress=False,threads=True,timeout=12)
    if raw.empty: raise ValueError('Provider returned no observations')
    close=raw['Close']
    if isinstance(close,pd.Series): close=close.to_frame(symbols[0])
    return close.reindex(columns=list(symbols)).sort_index().replace([np.inf,-np.inf],np.nan)

def global_metrics(close):
    rows=[]; changes={}; normalized={}
    for name in close:
        s=close[name].dropna(); s=s[s>0]
        if len(s)<2: continue
        rate=name in ('US 10Y yield','US 30Y yield')
        delta=(s.diff()*100 if rate else s.pct_change()*100)
        changes[name]=delta
        if not rate: normalized[name]=100*s/s.iloc[0]
        rows.append({'Asset':name,'Latest':s.iloc[-1],'Change':delta.iloc[-1],'Unit':'bp' if rate else '%','Period change':(s.iloc[-1]-s.iloc[0])*100 if rate else (s.iloc[-1]/s.iloc[0]-1)*100,'As of':str(s.index[-1].date()),'Previous':str(s.index[-2].date())})
    return pd.DataFrame(rows),pd.DataFrame(changes),pd.DataFrame(normalized)

def global_ui():
    st.header('Global market intelligence | Cross-asset research')
    st.caption('Yahoo Finance daily observations; delayed or incomplete. Local currencies, futures proxies and yield levels are not directly comparable investment returns.')
    groups=st.multiselect('Asset classes',list(GLOBAL_ASSETS),default=list(GLOBAL_ASSETS),key='mm13_groups')
    period=st.selectbox('History',['1mo','3mo','6mo','1y','2y'],index=2,key='mm13_period')
    assets={n:t for g in groups for n,t in GLOBAL_ASSETS[g].items()}
    if not assets: st.info('Select an asset class.'); return
    if st.button('Load / refresh global markets',key='mm13_load'):
        try:
            with st.spinner('Retrieving daily market data…'):
                global_data.clear(); raw=global_data(tuple(assets.values()),period)
            st.session_state['mm13_data']=(tuple(assets),period,raw.rename(columns={v:k for k,v in assets.items()}))
        except Exception as e: st.session_state.pop('mm13_data',None); st.error(f'Market data unavailable: {e}')
    saved=st.session_state.get('mm13_data')
    if not saved or saved[:2]!=(tuple(assets),period): st.info('Load market data to begin.'); return
    table,returns,normalized=global_metrics(saved[2])
    if table.empty: st.warning('Insufficient observations.'); return
    missing=set(assets)-set(table.Asset)
    if missing: st.warning('Unavailable: '+', '.join(sorted(missing)))
    pct=table[table.Unit=='%'].sort_values('Change',ascending=False)
    a,b,c=st.columns(3); a.metric('Available assets',len(table)); b.metric('Positive latest changes',int((pct.Change>0).sum())); c.metric('Negative latest changes',int((pct.Change<0).sum()))
    st.dataframe(table,use_container_width=True,hide_index=True)
    if not pct.empty:
        fig=go.Figure(go.Bar(x=pct.Change,y=pct.Asset,orientation='h',marker_color=['#36C99A' if x>=0 else '#F16C79' for x in pct.Change])); fig.update_layout(template='plotly_dark',title='Latest available session change (%)',height=max(350,25*len(pct)),yaxis=dict(autorange='reversed')); st.plotly_chart(fig,use_container_width=True)
        fig=go.Figure(go.Heatmap(z=[pct.Change.tolist()],x=pct.Asset,y=['Latest %'],colorscale='RdYlGn',zmid=0)); fig.update_layout(template='plotly_dark',title='Cross-asset performance heatmap',height=270); st.plotly_chart(fig,use_container_width=True)
    st.caption('Latest sessions may differ across markets; see dates in table. Yield changes are in basis points and excluded from percentage rankings.')
    if not normalized.empty:
        selected=st.multiselect('Performance comparison',list(normalized),default=list(normalized)[:5],key='mm13_compare')
        fig=go.Figure()
        for n in selected: fig.add_scatter(x=normalized.index,y=normalized[n],name=n,mode='lines',connectgaps=False)
        fig.update_layout(template='plotly_dark',title='Normalized price performance (first available = 100)'); st.plotly_chart(fig,use_container_width=True)
    if returns.shape[1]>1:
        corr=returns.corr(min_periods=10); counts=returns.notna().astype(int).T.dot(returns.notna().astype(int))
        fig=go.Figure(go.Heatmap(z=corr.values,x=corr.columns,y=corr.index,zmin=-1,zmax=1,colorscale='RdBu',customdata=counts.values,hovertemplate='%{y} / %{x}<br>Correlation: %{z:.2f}<br>Pairs: %{customdata}<extra></extra>')); fig.update_layout(template='plotly_dark',title='Cross-asset daily change correlations',height=650); st.plotly_chart(fig,use_container_width=True)
        st.caption('Pairwise available observations, minimum 10. Yield changes in bp; other changes in %. Different closing times and weekends can distort correlations.')
    st.download_button('Export global market summary',table.to_csv(index=False),'global_markets.csv','text/csv',key='mm13_export')
    st.download_button('Export daily changes',returns.to_csv(),'global_changes.csv','text/csv',key='mm13_returns')


@st.cache_data(ttl=5,max_entries=12,show_spinner=False)
def fetch_flow(asset):
    req=Request('https://api.exchange.coinbase.com/products/'+PRODUCTS[asset]+'/trades?limit=100',headers={'User-Agent':'QuantSystems/2.0','Accept':'application/json'})
    with urlopen(req,timeout=10) as response: raw=json.load(response)
    return raw

def flow_metrics(raw):
    rows=[]
    for r in raw:
        try:
            p,q=float(r['price']),float(r['size']); t=pd.to_datetime(r['time'],utc=True); ident=int(r['trade_id']); side=r['side']
            if not (math.isfinite(p) and math.isfinite(q) and p>0 and q>0 and pd.notna(t) and side in ('buy','sell')): continue
            # Coinbase reports maker side; aggressor is opposite.
            rows.append((ident,t,p,q,'Buy' if side=='sell' else 'Sell'))
        except (ValueError,TypeError,KeyError,OverflowError): continue
    d=pd.DataFrame(rows,columns=['ID','Time','Price','Size','Aggressor'])
    if d.empty: return d
    d=d.drop_duplicates('ID').sort_values('ID').reset_index(drop=True)
    d['Notional']=d.Price*d.Size; d['Signed volume']=np.where(d.Aggressor=='Buy',d.Size,-d.Size); d['CVD']=d['Signed volume'].cumsum()
    return d

def flow_snapshot(bids,asks,stamp,seq):
    b,a=bids[0][0],asks[0][0]; mid=(b+a)/2; qb,qa=bids[0][1],asks[0][1]
    B=sum(q for p,q in bids[:20]); A=sum(q for p,q in asks[:20]); bins=np.arange(-50,51,2); depth=np.zeros(len(bins))
    for p,q in bids+asks:
        offset=(p/mid-1)*10000
        if -51<=offset<51: depth[int(np.argmin(abs(bins-offset)))]+=q
    return {'Time':stamp,'Sequence':seq,'Mid':mid,'Microprice':(a*qb+b*qa)/(qb+qa),'Imbalance':(B-A)/(B+A),'Depth':depth.tolist()}

def flow_ui():
    st.header('Order flow intelligence | Trade tape & liquidity')
    st.caption('Coinbase public REST snapshots · Manual sampling · Read-only. Trade side is inverted from maker side to aggressor side.')
    asset=st.selectbox('Instrument',list(PRODUCTS),key='mm14_asset'); key='mm14_history_'+asset
    state=st.session_state.setdefault(key,{'trades':[],'books':[]})
    if st.button('Clear captured history',key='mm14_clear'):
        state={'trades':[],'books':[]}; st.session_state[key]=state
    if st.button('Capture / refresh market data',key='mm14_capture'):
        try:
            fetch_flow.clear(); raw=fetch_flow(asset); d=flow_metrics(raw)
            if d.empty: st.warning('No usable recent trades returned.')
            else:
                old={int(r['trade_id']):r for r in state['trades']}
                for r in raw:
                    try: old[int(r['trade_id'])]=r
                    except (KeyError,ValueError,TypeError): pass
                state['trades']=[old[i] for i in sorted(old)[-5000:]]
        except Exception as e: st.error(f'Trade feed unavailable: {e}')
        try:
            fetch_book.clear(asset); bids,asks,stamp,seq=fetch_book(asset)
            if not state['books'] or state['books'][-1]['Sequence']!=seq or seq=='Unknown': state['books']=(state['books']+[flow_snapshot(bids,asks,stamp,seq)])[-200:]
        except Exception as e: st.error(f'Book feed unavailable: {e}')
    d=flow_metrics(state['trades']); books=state['books']
    if d.empty and not books: st.info('Capture market data to begin.'); return
    if not d.empty:
        buy=d.loc[d.Aggressor=='Buy','Size'].sum(); sell=d.loc[d.Aggressor=='Sell','Size'].sum(); total=buy+sell
        for c,n,v in zip(st.columns(4),['Captured trades','Aggressive buy share','Net volume','VWAP'],[len(d),f'{buy/total:.1%}',f'{buy-sell:,.5f}',f'${d.Notional.sum()/total:,.4f}']): c.metric(n,v)
        st.caption(f'Captured trade times: {d.Time.min()} to {d.Time.max()} · Missing trades may occur between polls; CVD is captured-sample only.')
        fig=go.Figure(); fig.add_scatter(x=d.Time,y=d.CVD,name='CVD',line_color='#36C99A'); fig.update_layout(template='plotly_dark',title='Cumulative signed base volume'); st.plotly_chart(fig,use_container_width=True)
        fig=go.Figure();
        for side,color in [('Buy','#36C99A'),('Sell','#F16C79')]:
            s=d[d.Aggressor==side]; fig.add_scatter(x=s.Time,y=s.Price,mode='markers',name=side,marker=dict(color=color,size=np.clip(5+12*np.sqrt(s.Size/max(d.Size.max(),1e-12)),5,17)),customdata=s.Size,hovertemplate='%{y}<br>Size: %{customdata}<extra></extra>')
        fig.update_layout(template='plotly_dark',title='Trade tape | price and size'); st.plotly_chart(fig,use_container_width=True)
        bins=st.slider('Volume profile bins',10,80,30,key='mm14_bins'); lo,hi=d.Price.min(),d.Price.max(); edges=np.linspace(lo,hi if hi>lo else lo+max(lo*1e-6,1e-8),bins+1); centers=(edges[:-1]+edges[1:])/2
        fig=go.Figure()
        for side,color in [('Buy','#36C99A'),('Sell','#F16C79')]:
            s=d[d.Aggressor==side]; hist,_=np.histogram(s.Price,bins=edges,weights=s.Size); fig.add_bar(x=hist,y=centers,orientation='h',name=side,marker_color=color)
        fig.update_layout(template='plotly_dark',barmode='stack',title='Captured volume by price',xaxis_title='Base volume',yaxis_title='Price'); st.plotly_chart(fig,use_container_width=True)
        threshold=st.number_input('Large trade threshold (USD notional)',min_value=1.,value=10000.,key='mm14_large'); tape=d.drop(columns='Signed volume').sort_values('ID',ascending=False); st.subheader('Time & sales'); st.dataframe(tape.head(100),hide_index=True,use_container_width=True); st.subheader('Large trades'); st.dataframe(tape[tape.Notional>=threshold].head(100),hide_index=True,use_container_width=True); st.download_button('Export captured trades',d.to_csv(index=False),'order_flow.csv','text/csv',key='mm14_export')
    if books:
        b=pd.DataFrame(books); last=b.iloc[-1]; st.caption(f'Last book capture UTC: {last.Time} · {len(b)} snapshots')
        a,c,e=st.columns(3); a.metric('Mid',f'${last.Mid:,.4f}'); c.metric('Microprice',f'${last.Microprice:,.4f}'); e.metric('Top-20 imbalance',f'{last.Imbalance:+.1%}')
        fig=go.Figure(go.Heatmap(z=np.array(b.Depth.tolist()).T,x=list(range(1,len(b)+1)),y=np.arange(-50,51,2),colorscale='Viridis',colorbar=dict(title='Base size'))); fig.update_layout(template='plotly_dark',title='Sampled liquidity heatmap',xaxis_title='Capture number',yaxis_title='Distance from contemporaneous mid (bps)'); st.plotly_chart(fig,use_container_width=True)
        fig=go.Figure(go.Scatter(x=b.Time,y=b.Imbalance*100,mode='lines+markers')); fig.update_layout(template='plotly_dark',title='Top-20 order book imbalance (%)',yaxis_range=[-100,100]); st.plotly_chart(fig,use_container_width=True)
        st.caption('Heatmap uses relative price bins, not absolute price levels. Snapshots do not reveal cancellations, queue priority or continuous order flow.')
        st.download_button('Export book history',b.drop(columns='Depth').to_csv(index=False),'book_history.csv','text/csv',key='mm14_book_export')


def desk15_capture(asset, state):
    errors=[]
    try:
        bids,asks,stamp,seq=fetch_book(asset)
        snap=flow_snapshot(bids,asks,stamp,seq)
        state['book']=(bids[:40],asks[:40],stamp,seq)
        if not state['history'] or state['history'][-1]['Sequence']!=seq or seq=='Unknown':
            state['history']=(state['history']+[snap])[-200:]
    except Exception as exc: errors.append('Book: '+str(exc))
    try:
        raw=fetch_flow(asset)
        old={int(r['trade_id']):r for r in state['trades']}
        for r in raw:
            try: old[int(r['trade_id'])]=r
            except (KeyError,TypeError,ValueError): pass
        state['trades']=[old[i] for i in sorted(old)[-5000:]]
    except Exception as exc: errors.append('Trades: '+str(exc))
    return errors


def desk15_ui():
    st.markdown('''<style>
    [data-testid="stMetric"] {background:#101c2a;border:1px solid #26394b;padding:10px;border-radius:5px;}
    [data-testid="stMetricValue"] {font-family:monospace;font-size:1.35rem;}
    </style>''',unsafe_allow_html=True)
    st.header('Institutional trading desk')
    st.caption('Select an instrument and configure your panels. Capture a snapshot to begin.')
    st.caption('MARKET DATA / ORDER FLOW / PORTFOLIO • READ ONLY • Coinbase public snapshots')
    a,b,c=st.columns(3)
    asset=a.selectbox('Instrument',list(PRODUCTS),key='mm15_asset')
    auto=b.checkbox('Auto refresh',False,key='mm15_auto',disabled=not hasattr(st,'fragment'))
    interval=c.selectbox('Refresh seconds',[10,20,30,60],index=1,key='mm15_interval')
    panels=st.multiselect('Visible panels',['Depth','Order book','Trade tape','CVD','Liquidity heatmap','Imbalance','Portfolio','Watchlist','Derivatives'],default=['Depth','Order book','Trade tape','CVD','Liquidity heatmap','Portfolio','Watchlist'],key='mm15_panels')
    if not hasattr(st,'fragment'): st.caption('Automatic refresh requires a newer Streamlit version; manual capture is available.')
    def render():
        state=st.session_state.setdefault('mm15_'+asset,{'book':None,'history':[],'trades':[],'errors':[]})
        if st.button('Capture market snapshot',key='mm15_capture') or auto:
            state['errors']=desk15_capture(asset,state)
        for error in state['errors']: st.warning(error+' — any retained data may be stale.')
        if state['book']:
            try:
                age=max(0,(datetime.now(timezone.utc)-datetime.fromisoformat(state['book'][2])).total_seconds())
                st.caption(f'Book snapshot age: {age:.0f} seconds | '+('STALE — refresh recommended' if age>max(60,2*interval) else 'Recently retrieved'))
            except (ValueError,TypeError): st.caption('Snapshot age unavailable')
        if not panels: st.info('Select at least one visible panel to configure your desk.')
        def chart(fig,title,key):
            fig.update_layout(template='plotly_dark',title=title,height=285,paper_bgcolor='#101c2a',plot_bgcolor='#101c2a',margin=dict(l=15,r=15,t=42,b=25),font=dict(size=11,color='#c7d5e3'),legend=dict(orientation='h'),hovermode='closest',title_font=dict(size=14))
            fig.update_xaxes(gridcolor='#26394b',zerolinecolor='#26394b')
            fig.update_yaxes(gridcolor='#26394b',zerolinecolor='#26394b')
            st.plotly_chart(fig,use_container_width=True,key='mm15_'+key)
        d=flow_metrics(state['trades']); h=pd.DataFrame(state['history']); book=state['book']
        if book:
            bids,asks,stamp,seq=book; s=state['history'][-1]; mid=s['Mid']
            st.caption(f'{asset} | Book retrieved UTC {stamp} | Sequence {seq}')
            for col,n,v in zip(st.columns(4),['Mid','Spread','Microprice','Imbalance'],[f'${mid:,.4f}',f'{(asks[0][0]-bids[0][0])/mid*10000:.2f} bps',f'${s["Microprice"]:,.4f}',f'{s["Imbalance"]:+.1%}']): col.metric(n,v)
        else: st.info('Capture a snapshot or enable automatic refresh to begin.')
        for i in range(0,len(panels),2):
            for col,panel in zip(st.columns(2),panels[i:i+2]):
                with col:
                    st.markdown('**'+panel.upper()+'**')
                    if panel=='Depth' and book:
                        fig=go.Figure()
                        for rows,name,color in [(bids,'Bid','#36C99A'),(asks,'Ask','#F16C79')]:
                            p,q=zip(*rows); fig.add_scatter(x=p,y=np.cumsum(q),name=name,fill='tozeroy',line_color=color,line_shape='hv')
                        chart(fig,'Cumulative depth','depth')
                    elif panel=='Order book' and book:
                        ladder=pd.concat([pd.DataFrame(bids[:12],columns=['Bid','Bid size']),pd.DataFrame(asks[:12],columns=['Ask','Ask size'])],axis=1)
                        st.dataframe(ladder.style.format('{:,.4f}',na_rep='—').set_properties(subset=['Bid','Bid size'],**{'color':'#168b70'}).set_properties(subset=['Ask','Ask size'],**{'color':'#d85b69'}),hide_index=True,use_container_width=True,height=285)
                    elif panel=='Trade tape' and not d.empty:
                        st.caption(f'Latest captured trade UTC: {d.Time.max()}')
                        st.dataframe(d[['Time','Aggressor','Price','Size']].tail(30).iloc[::-1],hide_index=True,use_container_width=True,height=285)
                    elif panel=='CVD' and not d.empty:
                        chart(go.Figure(go.Scatter(x=d.Time,y=d.CVD,line_color='#36C99A')),'Captured signed volume','cvd')
                    elif panel=='Liquidity heatmap' and not h.empty:
                        chart(go.Figure(go.Heatmap(z=np.array(h.Depth.tolist()).T,x=list(range(1,len(h)+1)),y=np.arange(-50,51,2),colorscale='Viridis')),'Relative depth (bps from mid)','heat')
                    elif panel=='Imbalance' and not h.empty:
                        chart(go.Figure(go.Scatter(x=h.Time,y=h.Imbalance*100)),'Top-20 imbalance (%)','imb')
                    elif panel=='Watchlist':
                        rows=[]
                        for symbol in PRODUCTS:
                            try:
                                bb,aa,ts,_=fetch_book(symbol); m=(bb[0][0]+aa[0][0])/2
                                rows.append([symbol,m,(aa[0][0]-bb[0][0])/m*10000,ts])
                            except Exception: rows.append([symbol,None,None,'Unavailable'])
                        st.dataframe(pd.DataFrame(rows,columns=['Market','Mid','Spread bps','Retrieved UTC']),hide_index=True,use_container_width=True)
                    elif panel=='Portfolio':
                        account=st.session_state.get('mm9_account')
                        if account and account.get('mid') is not None:
                            eq=account['cash']+account['inventory']*account['mid']; st.caption(account['asset']+' • Last paper mark, not live revaluation')
                            x,y=st.columns(2); x.metric('Equity',f'${eq:,.2f}'); y.metric('P&L',f'${eq-account["initial"]:+,.2f}'); x.metric('Exposure',f'{account["inventory"]*account["mid"]/eq:.1%}' if eq>0 else 'N/A'); y.metric('Drawdown',f'{1-eq/account["peak"]:.1%}' if account['peak']>0 else 'N/A'); st.write('Risk status: '+str(account['reason']))
                            if account['history']: chart(go.Figure(go.Scatter(x=pd.DataFrame(account['history']).Time,y=pd.DataFrame(account['history']).Equity)),'Paper equity','equity')
                        else: st.info('Create and advance an account in Paper trading.')
                    elif panel=='Derivatives':
                        st.info('Listed options use a separate underlying. Open Derivatives intelligence for observed chains and Greeks.')
                        x,y=np.meshgrid(np.linspace(.7,1.3,25),[7,14,30,60,90,180]); z=100*(.45+.35*np.log(x)**2-.12*np.log(x)+.08*np.exp(-y/45))
                        chart(go.Figure(go.Surface(x=x,y=y,z=z,colorscale='Viridis')),'Illustrative IV surface (%)','iv')
                    else: st.caption('Awaiting usable market data.')
        st.caption('Captured samples only; trades can be missed between polls. Auto refresh runs only in an active desk session and never advances paper orders.')
    if hasattr(st,'fragment'):
        st.fragment(run_every=interval if auto else None)(render)()
    else: render()


def main():
    st.markdown("""<style>
    [data-testid="stMainBlockContainer"] {max-width: 1600px; padding-top: 2rem;}
    [data-testid="stMetric"] {background:#101c2a;color:#e5edf5;border:1px solid #30465b;border-radius:6px;padding:12px;}
    [data-testid="stMetric"] label, [data-testid="stMetricValue"] {color:#e5edf5;}
    [data-testid="stMetricValue"] {font-variant-numeric:tabular-nums;font-size:1.4rem;}
    [data-testid="stDataFrame"] {border:1px solid #30465b;border-radius:5px;}
    </style><div style="background:#091624;border:1px solid #30465b;border-left:4px solid #36c99a;padding:20px 24px;margin-bottom:16px;border-radius:6px;color:#e5edf5"><div style="font-size:11px;letter-spacing:3px;color:#75d8bc">CREIGHTON / QUANT SYSTEMS</div><div style="font-size:30px;font-weight:650">Market Maker <span style="font-size:14px;color:#75d8bc">V15.1</span></div><div style="font-size:12px;color:#a9bdcf">INSTITUTIONAL RESEARCH DESK · SIMULATION ONLY</div></div>""",unsafe_allow_html=True)
    page=st.sidebar.radio('Market Maker workspace',['Institutional trading desk','Institutional workstation','Order flow intelligence','Global market intelligence','Derivatives intelligence','Command center','Account backup & recovery','Order book & liquidity','Trading simulation','Avellaneda–Stoikov','Inventory & risk','Execution & costs','Historical backtesting','Adaptive & machine learning','Paper trading'],key='mm3_page')
    if page=='Institutional trading desk': desk15_ui()
    elif page=='Institutional workstation': institutional_ui()
    elif page=='Order flow intelligence': flow_ui()
    elif page=='Global market intelligence': global_ui()
    elif page=='Derivatives intelligence': derivatives_ui()
    elif page=='Command center': command_center()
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
