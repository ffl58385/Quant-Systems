import json
import math
from datetime import datetime, timezone
from markets47 import BOOKS, CASH, FX
import streamlit as st
import numpy as np
import pandas as pd
import plotly.graph_objects as go

PRODUCTS = CASH.copy()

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

def demo_prints(asset, second):
    """Synthetic, rolling block of 100 prints for the cash-only legacy sandbox."""
    b=BOOKS[asset]
    times=np.arange(second*10-99,second*10+1,dtype='int64')
    seed=list(PRODUCTS).index(asset)+1
    frames=[]
    for t in times:
        center=round(b.reference/b.tick)
        mid=center+int(round((.001*np.sin(t/60+seed)+.0004*np.sin(t/21))*center))
        side='sell' if np.sin(t*1.718+seed)+.3*np.cos(t/7)>0 else 'buy'
        price=round((mid+(1 if side=='sell' else -1))*b.tick,7)
        frames.append(dict(time=datetime.fromtimestamp(t/10,timezone.utc).isoformat(),
                           price=price,trade_id=int(t),size=int(1+abs(3*np.cos(t/5)))*b.unit,side=side))
    return frames

@st.cache_data(ttl=5,max_entries=24,show_spinner=False)
def fetch_book(asset):
    now=datetime.now(timezone.utc)
    second=int(now.timestamp())
    row=demo_prints(asset,second)[-1]
    b=BOOKS[asset]
    mid=row['price']+(-1 if row['side']=='sell' else 1)*b.tick
    rng=np.random.default_rng(second+list(PRODUCTS).index(asset))
    def levels(sign):
        return [(round(mid+sign*(j+1)*b.tick,7),int(q)*b.unit) for j,q in enumerate(rng.integers(2,10,50))]
    return levels(-1),levels(1),now.isoformat(timespec='seconds'),str(second)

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
    mode=st.sidebar.radio('Data source',['Simulated tape','Synthetic laboratory'],key='mm_mode')
    asset=st.sidebar.selectbox('Instrument',list(PRODUCTS),key='mm_asset')
    levels=st.sidebar.slider('Displayed depth levels per side',5,50,15,key='mm_levels')
    if mode.startswith('Simulated'):
        if st.sidebar.button('Refresh order book',key='mm_refresh'): fetch_book.clear(asset)
        try:
            with st.spinner('Retrieving simulated snapshot…'): bids,asks,stamp,sequence=fetch_book(asset)
        except Exception as exc:
            st.error('Simulated snapshot unavailable. Retry or explicitly select Synthetic laboratory.')
            st.caption(type(exc).__name__); return
        st.caption(f'Simulated book · Generated UTC: {stamp} · Sequence: {sequence} · Manual refresh, not streaming')
    else:
        base=BOOKS[asset].reference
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
    export=pd.concat(frames,ignore_index=True); export['Instrument']=asset; export['Source']=mode; export['Retrieved UTC']=stamp if mode.startswith('Simulated') else ''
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

def simulate(mid=550., capital=10000., steps=1000, spread=10., volatility=5., quantity=.01, fee=2., arrival=.25, limit=.1, seed=42, strategy="Fixed", gamma=.1, k=1., intensity=.5):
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
    asset=st.selectbox('Instrument',list(PRODUCTS))
    with st.form('mm3_settings'):
        a,b,c=st.columns(3)
        with a:
            mid=st.number_input('Starting mid-price (USD)',min_value=.01,value=float(BOOKS[asset].reference),key='sim_price_'+asset)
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
            mid=st.number_input('Initial mid (USD)',min_value=1.,value=550.)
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

def risk_simulation(capital=10000., mid=550., steps=1000, exposure=.3, loss=.03, drawdown=.05, breaker=30., volatility=5., shock=0., seed=42, emergency=False, strategy='AS', quantity=.01, fee=2., rebalance=True):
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
            mid=st.number_input('Initial price (USD)',min_value=1.,value=550.)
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

def execution_simulation(steps=1000, mid=550., capital=10000., quantity=.01, spread=10., maker_fee=2., taker_fee=5., latency=2, lifetime=10, queue=.02, flow=.015, volatility=5., impact=5., seed=42, liquidate=True):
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
            mid=st.number_input('Starting price USD',min_value=1.,value=550.)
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
    d=yf.Ticker(PRODUCTS[asset]).history(period=period,interval=interval,auto_adjust=True)
    d=d[['Open','High','Low','Close','Volume']].dropna().sort_index()
    d=d[~d.index.duplicated()]
    # Exclude the potentially incomplete final candle.
    return d.iloc[:-1]


def historical_sim(d, strategy='Fixed', spread=20., capital=10000., order_fraction=.02, fee=5., exposure=.3, gamma=.0001, k=.02, penetration=2., bars_per_year=252):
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
        kwargs=dict(capital=capital,fee=fee,exposure=exposure,gamma=gamma,k=k,order_fraction=fraction,penetration=penetration,bars_per_year=252*((24 if asset in FX else 7) if interval=='1h' else 1))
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
    st.warning('Virtual funds only. Manual Simulated tapes; no exchange orders, background trading or guaranteed fills. Quotes are simulated at their limit price only if a later snapshot crosses them.')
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
            if seq=='Unknown': raise ValueError('Missing simulation sequence')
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
    if st.button('Check simulated market feed'):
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
    mode=b.selectbox('Feed',['Synthetic demonstration','Simulated tape'],key='desk_mode')
    if c.button('Refresh snapshot',key='desk_refresh'): fetch_book.clear()
    try:
        if mode=='Simulated tape': bids,asks,stamp,seq=fetch_book(asset)
        else:
            bids,asks=synthetic(BOOKS[asset].reference,5,40,42); stamp='Synthetic'; seq='Demo'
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
    st.caption('Local clocks at financial centers; not live capital flows or exchange opening status.')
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
    ticker=yf.Ticker(symbol); hist=ticker.history(period='5d',auto_adjust=True)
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
    st.caption('Yahoo Finance listed US equity / ETF options. Quotes may be delayed or stale.')
    c=st.columns(4); symbol=c[0].text_input('Ticker','SPY',key='mm12_symbol').strip().upper(); count=c[1].slider('Expirations',1,12,5); rate=c[2].number_input('Risk-free rate (%)',-5.,25.,4.); div=c[3].number_input('Dividend yield (%)',0.,30.,0.)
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


GLOBAL_ASSETS = {'Equities':{'S&P 500':'^GSPC','Nasdaq 100':'^NDX','Dow Jones':'^DJI','FTSE 100':'^FTSE','DAX':'^GDAXI','CAC 40':'^FCHI','Nikkei 225':'^N225','Hang Seng':'^HSI','Shanghai':'000001.SS'},'FX':{'EUR/USD':'EURUSD=X','GBP/USD':'GBPUSD=X','USD/JPY':'JPY=X','AUD/USD':'AUDUSD=X','USD/CAD':'CAD=X','NZD/USD':'NZDUSD=X','USD index':'DX-Y.NYB'},'Commodities':{'Gold futures':'GC=F','Silver futures':'SI=F','WTI futures':'CL=F','Brent futures':'BZ=F'},'Rates & risk':{'US 10Y yield':'^TNX','US 30Y yield':'^TYX','VIX':'^VIX'}}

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
    return demo_prints(asset,int(datetime.now(timezone.utc).timestamp()))

def flow_metrics(raw):
    rows=[]
    for r in raw:
        try:
            p,q=float(r['price']),float(r['size']); t=pd.to_datetime(r['time'],utc=True); ident=int(r['trade_id']); side=r['side']
            if not (math.isfinite(p) and math.isfinite(q) and p>0 and q>0 and pd.notna(t) and side in ('buy','sell')): continue
            # The simulator reports maker side; aggressor is opposite.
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
    st.caption('Simulated prints and depth · Manual sampling · Read-only. Trade side is inverted from maker side to aggressor side.')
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
    st.caption('MARKET DATA / ORDER FLOW / PORTFOLIO • READ ONLY • Synthetic snapshots')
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


def sabr16(k,t,a,b,r,n):
    # Hagan lognormal approximation, forward normalized to one.
    k=np.asarray(k,float); l=np.log(1/k); p=k**((1-b)/2); z=n/a*p*l
    x=np.log((np.sqrt(1-2*r*z+z*z)+z-r)/(1-r))
    ratio=np.divide(z,x,out=np.ones_like(z),where=np.abs(z)>1e-7)
    return a/(p*(1+(1-b)**2*l*l/24+(1-b)**4*l**4/1920))*ratio*(1+t*((1-b)**2*a*a/(24*p*p)+r*b*n*a/(4*p)+(2-3*r*r)*n*n/24))

@st.cache_data(ttl=900,show_spinner=False)
def research16_prices(symbol):
    import yfinance as yf
    d=yf.Ticker(symbol).history(period='2y',interval='1d',auto_adjust=True)
    return d[['Open','High','Low','Close','Volume']].dropna().sort_index().iloc[:-1]

def research16_ui():
    st.header('Advanced quantitative research')
    st.caption('V16.0 | Stochastic dynamics and strategy diagnostics | Research only')
    tab=st.radio('Research laboratory',['SABR & Dupire','Stochastic dynamics','Strategy diagnostics'],horizontal=True,key='v16_lab')
    def plot(fig,title):
        fig.update_layout(template='plotly_dark',title=title,paper_bgcolor='#101c2a',plot_bgcolor='#101c2a',margin=dict(l=35,r=20,t=45,b=35),height=400)
        st.plotly_chart(fig,use_container_width=True)
    if tab=='SABR & Dupire':
        st.caption('Illustrative model parameters, not calibrated market quotes. Forward normalized to 1; zero carry.')
        a=st.slider('Alpha',.05,.8,.3); b=st.slider('Beta',0.,1.,.7); r=st.slider('Rho',-.9,.9,-.4); n=st.slider('Volatility of volatility',.05,1.,.4)
        k=np.exp(np.linspace(-.4,.4,101)); t=np.linspace(.03,1,81); iv=sabr16(k[None,:],t[:,None],a,b,r,n)
        w=iv**2*t[:,None]; y=np.log(k); wy=np.gradient(w,y,axis=1); wyy=np.gradient(wy,y,axis=1); wt=np.gradient(w,t,axis=0)
        den=(1-y[None,:]*wy/(2*w))**2-wy**2/4*(1/w+.25)+wyy/2
        local=np.sqrt(np.divide(wt,den,out=np.full_like(w,np.nan),where=(den>0)&(wt>0)))
        local[[0,-1],:]=np.nan; local[:,[0,-1]]=np.nan
        for col,z,title in zip(st.columns(2),[iv,local],['SABR implied volatility','Dupire local volatility']):
            with col: plot(go.Figure(go.Surface(x=y,y=t,z=z*100,colorscale='Turbo')) ,title+' (%)')
        st.caption('Invalid local variance and numerical boundaries are masked. This approximation is not guaranteed arbitrage-free.')
        return
    symbol=st.selectbox('Instrument',[*FX.values(),'NQ=F','GC=F','ES=F','SPY'],key='v16_symbol')
    try:
        d=research16_prices(symbol); close=d.Close.astype(float); ret=np.log(close).diff().dropna()
        if len(ret)<100 or not np.isfinite(ret).all(): raise ValueError('Insufficient valid prices')
    except Exception as e: st.warning('Historical data unavailable: '+str(e)); return
    st.caption(f'Yahoo Finance daily bars through {d.index[-1]} | Futures continuous series, not contract-level execution data')
    if tab=='Stochastic dynamics':
        x=ret.to_numpy(); mu=x.mean(); sig=x.std(ddof=1); horizon=np.arange(1,61); grid=np.linspace(-5*sig*np.sqrt(60),5*sig*np.sqrt(60),180); sd=sig*np.sqrt(horizon[:,None]); density=np.exp(-.5*((grid-horizon[:,None]*mu)/sd)**2)/(sd*np.sqrt(2*np.pi))
        plot(go.Figure(go.Surface(x=grid,y=horizon,z=density,colorscale='Inferno')),'Fokker–Planck density: constant drift/diffusion')
        alpha=.08; beta=.9; omega=(1-alpha-beta)*sig**2; v=sig**2
        for e in x-mu: v=omega+alpha*e*e+beta*v
        vs=[]
        for h in horizon: vs.append(v); v=omega+(alpha+beta)*v
        band=1.96*np.sqrt(np.cumsum(vs)); fig=go.Figure(); fig.add_scatter(x=horizon,y=mu*horizon+band,name='Upper'); fig.add_scatter(x=horizon,y=mu*horizon-band,fill='tonexty',name='Lower'); plot(fig,'GARCH(1,1) scenario envelope (fixed coefficients, normal approximation)')
        q=np.linspace(.005,.995,300); u=np.quantile(x[:len(x)//2],q); v=np.quantile(x[len(x)//2:],q); st.metric('Approximate Wasserstein-2 distance',f'{np.sqrt(np.mean((u-v)**2)):.5f}')
        fig=go.Figure()
        for f in [0,.25,.5,.75,1]: fig.add_scatter(x=(1-f)*u+f*v,y=q,name=f't={f}')
        plot(fig,'Wasserstein geodesic — empirical quantile interpolation (CDF)')
        fig=go.Figure(go.Candlestick(x=d.index,open=d.Open,high=d.High,low=d.Low,close=close)); fig.add_scatter(x=d.index,y=d.High.rolling(20).max().shift(1),name='Prior 20-bar high'); fig.add_scatter(x=d.index,y=d.Low.rolling(20).min().shift(1),name='Prior 20-bar low'); plot(fig,'Historical price and rolling range boundaries')
    else:
        st.caption('Illustrative long/flat moving-average strategy; signal at prior close, execution at next open, open-to-open returns. Not a market-making backtest.')
        fee=st.slider('One-way cost (bps)',0,50,5); signal=(close>close.rolling(20).mean()).astype(float).shift(1).fillna(0); op=d.Open; gross=op.shift(-1)/op-1; net=(signal*gross-signal.diff().abs().fillna(0)*fee/10000).dropna(); net=net.iloc[20:]; eq=(1+net).cumprod(); dd=eq/eq.cummax().clip(lower=1)-1
        plot(go.Figure(go.Scatter(x=eq.index,y=eq-1,fill='tozeroy')),'Net cumulative return'); plot(go.Figure(go.Scatter(x=dd.index,y=dd,fill='tozeroy',line_color='#F16C79')),'Drawdown')
        monthly=(1+net).groupby(net.index.strftime('%Y-%m')).prod()-1; annual=(1+net).groupby(net.index.year).prod()-1
        for s,title in [(monthly,'Monthly returns'),(annual,'Annual returns')]: plot(go.Figure(go.Bar(x=s.index.astype(str),y=s,marker_color=np.where(s>=0,'#36C99A','#F16C79'))),title)
        plot(go.Figure(go.Histogram(x=net,nbinsx=45)),'Daily net return distribution'); plot(go.Figure(go.Bar(x=list(range(1,21)),y=[net.autocorr(i) for i in range(1,21)])),'Return autocorrelation')
        rng=np.random.default_rng(42); paths=np.cumprod(1+rng.choice(net.to_numpy(),size=(2000,252)),axis=1); fig=go.Figure()
        for p in paths[:60]: fig.add_scatter(y=p-1,line=dict(width=.6,color='rgba(80,160,190,.2)'),showlegend=False)
        for q in [.05,.5,.95]: fig.add_scatter(y=np.quantile(paths,q,axis=0)-1,name=str(q))
        plot(fig,'IID bootstrap — 2,000 paths, 252 bars'); st.metric('Simulated losing horizon fraction',f'{(paths[:,-1]<1).mean():.1%}'); st.caption('Conditional on historical sample; ignores regime shifts and serial dependence. Not a forecast guarantee.')
        p=np.linspace(.05,.95,80); f=np.linspace(0,.5,80); odds=st.slider('Hypothetical win/loss payoff ratio',.2,4.,1.); g=p[None,:]*np.log1p(f[:,None]*odds)+(1-p[None,:])*np.log1p(-f[:,None]); plot(go.Figure(go.Surface(x=p,y=f,z=g,colorscale='Viridis')),'Kelly expected log growth (hypothetical binary payoff)')
        st.download_button('Export strategy daily returns',net.rename('net_return').to_csv(),'strategy_returns.csv')


def kyle161(d, seconds=5):
    d=d.sort_values('ID').copy()
    # Restrict to contiguous exchange trade IDs to avoid polling gaps.
    d=d.iloc[np.r_[True,np.diff(d.ID.to_numpy())!=1].nonzero()[0][-1]:]
    b=d.set_index('Time').sort_index().resample(f'{seconds}s').agg({'Price':'last','Signed volume':'sum'})
    b['Price']=b.Price.ffill(); b['Change']=b.Price.diff(); b=b.dropna().iloc[1:-1]
    x=b['Signed volume'].to_numpy(); y=b.Change.to_numpy()
    if len(x)<10 or np.std(x)==0 or np.std(y)==0: raise ValueError('Need at least ten usable bins with varying prices and signed volume.')
    slope,intercept=np.polyfit(x,y,1); b['Fitted']=intercept+slope*x
    return b,slope,1-np.sum((y-b.Fitted)**2)/np.sum((y-y.mean())**2)


def hawkes161(times, mu, branching, decay):
    t=np.asarray(times,float); t=np.sort(t); t=t-t[0]
    if mu<=0 or decay<=0 or not 0<=branching<1: raise ValueError('Invalid stationary parameters')
    a=branching*decay; memory=0.; intensity=[]
    for i,v in enumerate(t):
        if i: memory=np.exp(-decay*(v-t[i-1]))*(memory+1)
        intensity.append(mu+a*memory)
    return t,np.array(intensity)


def mfdfa161(x):
    x=np.asarray(x,float); x=x[np.isfinite(x)]
    if len(x)<256 or np.std(x)==0: raise ValueError('Need 256 or more varying observations')
    y=np.cumsum(x-x.mean()); scales=np.unique(np.geomspace(8,len(y)//4,14).astype(int)); q=np.arange(-4.,4.1,.5); fs=[]
    for s in scales:
        n=len(y)//s; seg=np.concatenate([y[:n*s].reshape(n,s),y[-n*s:].reshape(n,s)])
        t=np.arange(s,dtype=float); t-=t.mean(); residual=seg-seg.mean(axis=1,keepdims=True)-(seg@t/(t@t))[:,None]*t
        v=np.mean(residual**2,axis=1)
        if np.any(v<=0): continue
        fs.append((s,[np.exp(.5*np.log(v).mean()) if z==0 else np.mean(v**(z/2))**(1/z) for z in q]))
    if len(fs)<5: raise ValueError('Insufficient valid scales')
    scales=np.array([s for s,f in fs]); F=np.array([f for s,f in fs]); h=np.polyfit(np.log(scales),np.log(F),1)[0]; tau=q*h-1; alpha=np.gradient(tau,q); spectrum=q*alpha-tau
    return scales,q,F,h,alpha,spectrum


def micro161_ui():
    st.header('Advanced market microstructure')
    st.caption('V16.1 | Empirical price impact · Event excitation · Multifractal scaling')
    tab=st.radio('Laboratory',['Kyle price impact','Hawkes excitation','Multifractal DFA'],horizontal=True,key='mm161_tab')
    def plot(fig,title,x,y):
        fig.update_layout(template='plotly_dark',paper_bgcolor='#101c2a',plot_bgcolor='#101c2a',title=title,xaxis_title=x,yaxis_title=y,height=390)
        st.plotly_chart(fig,use_container_width=True)
    if tab=='Multifractal DFA':
        symbol=st.selectbox('Instrument',[*FX.values(),'NQ=F','GC=F','ES=F','SPY'],key='mm161_symbol')
        try:
            d=research16_prices(symbol); x=np.log(d.Close.where(d.Close>0)).diff().dropna(); scales,q,F,h,a,f=mfdfa161(x)
        except Exception as e: st.warning(str(e)); return
        st.caption(f'Yahoo Finance daily log returns through {d.index[-1]} · Linear detrending · {len(x)} observations')
        c1,c2=st.columns(2); c1.metric('Generalized H(2)',f'{h[np.where(q==2)[0][0]]:.3f}'); c2.metric('Spectrum width',f'{np.ptp(a):.3f}')
        fig=go.Figure()
        for i in [0,8,12,16]: fig.add_scatter(x=scales,y=F[:,i],name=f'q={q[i]:g}')
        fig.update_xaxes(type='log'); fig.update_yaxes(type='log'); plot(fig,'Fluctuation scaling','Window (bars)','Fq')
        plot(go.Figure(go.Scatter(x=q,y=h,mode='lines+markers')),'Generalized Hurst exponents','q','h(q)')
        plot(go.Figure(go.Scatter(x=a,y=f,mode='lines+markers',line_color='#36C99A')),'Singularity spectrum','Alpha','f(alpha)')
        st.caption('Finite samples, heavy tails and nonstationarity can create apparent multifractality. No trading signal or significance claim.')
        st.download_button('Export spectrum',pd.DataFrame({'q':q,'h':h,'alpha':a,'f':f}).to_csv(index=False),'mfdfa.csv'); return
    asset=st.selectbox('Market',list(PRODUCTS),key='mm161_asset'); key='mm161_raw_'+asset
    if st.button('Capture simulated trades',key='mm161_capture'):
        try: fetch_flow.clear(); st.session_state[key]=fetch_flow(asset)
        except Exception as e: st.error(str(e))
    raw=st.session_state.get(key,st.session_state.get('mm14_history_'+asset,{}).get('trades',[])); d=flow_metrics(raw)
    if d.empty: st.info('Capture trades or collect data in Order flow intelligence first.'); return
    d=d.sort_values('ID'); starts=np.flatnonzero(np.r_[True,np.diff(d.ID.to_numpy())!=1]); d=d.iloc[starts[-1]:].copy()
    st.caption(f'Latest contiguous trade-ID segment: {len(d)} trades · {d.Time.min()} to {d.Time.max()} · Sample only')
    if tab=='Kyle price impact':
        seconds=st.select_slider('Aggregation (seconds)',options=[1,2,5,10,30],value=2,key='mm161_bins')
        try: b,slope,r2=kyle161(d,seconds)
        except Exception as e: st.warning(str(e)); return
        c1,c2,c3=st.columns(3); c1.metric('Lambda (USD / base unit)',f'{slope:.6g}'); c2.metric('R²',f'{r2:.3f}'); c3.metric('Bins',len(b))
        fig=go.Figure(go.Scatter(x=b['Signed volume'],y=b.Change,mode='markers',name='Observed')); s=b.sort_values('Signed volume'); fig.add_scatter(x=s['Signed volume'],y=s.Fitted,name='OLS fit'); plot(fig,'Contemporaneous price impact','Signed base volume','Price change (USD)')
        st.caption('Trade-price changes, not midpoint changes; descriptive OLS with intercept, not causal or predictive. Empty bins carry forward price; boundary bins excluded.')
        st.download_button('Export regression bins',b.to_csv(),'kyle.csv')
    else:
        t=d.Time.sort_values().astype('int64').to_numpy()/1e9
        if len(t)<2 or t[-1]<=t[0]: st.warning('Insufficient distinct event times'); return
        rate=(len(t)-1)/(t[-1]-t[0]); branching=st.slider('Branching ratio',0.,.95,.5,key='mm161_branch'); decay=st.slider('Decay per second',.1,10.,1.,key='mm161_decay'); mu=max(rate*(1-branching),1e-9)
        elapsed,intensity=hawkes161(t,mu,branching,decay)
        c1,c2,c3=st.columns(3); c1.metric('Baseline / second',f'{mu:.3f}'); c2.metric('Branching ratio',f'{branching:.2f}'); c3.metric('Observed rate / second',f'{rate:.2f}')
        plot(go.Figure(go.Scatter(x=elapsed,y=intensity,line_color='#36C99A')),'Hawkes pre-event conditional intensity','Elapsed seconds','Events / second')
        st.caption('Scenario parameters, not maximum-likelihood estimates. Empty prehistory assumed; tied timestamps ordered as recorded. No high/low reversal probability inferred.')
        st.download_button('Export intensity',pd.DataFrame({'seconds':elapsed,'intensity':intensity}).to_csv(index=False),'hawkes.csv')


def garch162(x):
    from scipy.optimize import minimize
    x=np.asarray(x,float); x=x[np.isfinite(x)]
    if len(x)<100 or np.std(x)<1e-10: raise ValueError('Need at least 100 varying returns')
    mu=x.mean(); scale=x.std(); e=(x-mu)/scale
    def path(p):
        w,a,b=p; h=np.ones(len(e))
        for i in range(1,len(e)): h[i]=w+a*e[i-1]**2+b*h[i-1]
        return h
    def loss(p):
        h=path(p); return .5*np.sum(np.log(h)+e**2/h)
    fits=[minimize(loss,p,method='SLSQP',bounds=[(1e-7,3),(0,.998),(0,.998)],constraints=[{'type':'ineq','fun':lambda p:.999-p[1]-p[2]}],options={'maxiter':500,'ftol':1e-9}) for p in [[.05,.08,.87],[.2,.15,.65],[.8,.05,.15]]]
    good=[f for f in fits if f.success and np.isfinite(f.fun) and sum(f.x[1:])<=.999001]
    if not good: raise ValueError('GARCH optimization failed')
    f=min(good,key=lambda f:f.fun); w,a,b=f.x
    return mu,w*scale**2,a,b,path(f.x)*scale**2


def sabr162(k,t,iv,beta):
    from scipy.optimize import least_squares
    k=np.asarray(k,float); iv=np.asarray(iv,float)
    if len(k)<6 or len(np.unique(k))<6: raise ValueError('Need six distinct strikes')
    def residual(p): return sabr16(k,t,p[0],beta,p[1],p[2])-iv
    fits=[least_squares(residual,[np.clip(np.median(iv),.005,4),r,.5],bounds=([.001,-.98,.001],[5,.98,5]),max_nfev=1000) for r in [-.5,0,.5]]
    good=[f for f in fits if f.success and np.isfinite(f.cost)]
    if not good: raise ValueError('SABR calibration failed')
    return min(good,key=lambda f:f.cost).x


def calibrated162_ui():
    st.header('Calibrated stochastic volatility')
    st.caption('V16.2 | Historical estimation and observed option IV calibration')
    tab=st.radio('Model',['GARCH & regimes','SABR calibration'],horizontal=True,key='mm162_tab')
    def plot(fig,title):
        fig.update_layout(template='plotly_dark',title=title,height=390,paper_bgcolor='#101c2a',plot_bgcolor='#101c2a'); st.plotly_chart(fig,use_container_width=True)
    if tab=='GARCH & regimes':
        symbol=st.selectbox('Instrument',[*FX.values(),'NQ=F','GC=F','ES=F','SPY'],key='mm162_symbol')
        horizon=st.slider('Forecast bars',5,90,30,key='mm162_horizon')
        try:
            d=research16_prices(symbol); x=np.log(d.Close.where(d.Close>0)).diff().dropna(); split=int(len(x)*.8); train=x.iloc[:split]; test=x.iloc[split:]; mu,w,a,b,h=garch162(train)
        except Exception as e: st.warning(str(e)); return
        annual=252
        nxt=w+a*(train.iloc[-1]-mu)**2+b*h[-1]; held=[]
        for v in test: held.append(nxt); nxt=w+a*(v-mu)**2+b*nxt
        hist=pd.Series(np.sqrt(np.r_[h,held]*annual)*100,index=x.index); thresholds=np.quantile(hist.iloc[:split],[.33,.67]); regime='Low' if hist.iloc[-1]<thresholds[0] else 'High' if hist.iloc[-1]>thresholds[1] else 'Moderate'
        c=st.columns(4); c[0].metric('Alpha',f'{a:.4f}'); c[1].metric('Beta',f'{b:.4f}'); c[2].metric('Persistence',f'{a+b:.4f}'); c[3].metric('Latest regime',regime)
        fig=go.Figure(go.Scatter(x=hist.index,y=hist,name='Conditional volatility')); fig.add_hline(y=thresholds[0],line_dash='dot'); fig.add_hline(y=thresholds[1],line_dash='dot'); plot(fig,'Annualized volatility (%) — training and held-out observations')
        future=[]
        for _ in range(horizon): future.append(nxt); nxt=w+(a+b)*nxt
        plot(go.Figure(go.Scatter(x=np.arange(1,horizon+1),y=np.sqrt(np.array(future)*annual)*100)), 'Conditional volatility forecast (%)')
        hv=np.asarray(held); realized=(test.to_numpy()-mu)**2; baseline=np.mean((train-mu)**2)
        st.dataframe(pd.DataFrame({'Model':['GARCH','Constant training variance'],'Holdout QLIKE':[np.mean(np.log(hv)+realized/hv),np.mean(np.log(baseline)+realized/baseline)]}),hide_index=True)
        st.caption(f'Gaussian likelihood; mean fixed to training average. Chronological 80/20 split; parameters frozen in holdout. Lower QLIKE is better. Regime cutoffs are training terciles, not latent states. Data through {x.index[-1]}. Omega={w:.6g}.')
        st.download_button('Export volatility history',hist.rename('annualized_vol_pct').to_csv(),'garch_volatility.csv'); return
    symbol=st.text_input('Options ticker','SPY',key='mm162_options').strip().upper(); beta=st.slider('Fixed beta',0.,1.,.7,key='mm162_beta'); rate=st.number_input('Risk-free rate (%)',-5.,25.,4.,key='mm162_rate'); div=st.number_input('Dividend yield (%)',0.,30.,0.,key='mm162_div')
    if st.button('Load options',key='mm162_load'):
        try: st.session_state['mm162_data']=(symbol,derivatives_data(symbol,8))
        except Exception as e: st.session_state.pop('mm162_data',None); st.error(str(e))
    saved=st.session_state.get('mm162_data')
    if not saved or saved[0]!=symbol: st.info('Load options to calibrate.'); return
    spot,stamp,d,errors=saved[1]; d=d.copy()
    for e in errors: st.warning(e)
    for col in ['strike','bid','ask','impliedVolatility']: d[col]=pd.to_numeric(d[col],errors='coerce')
    d['days']=(pd.to_datetime(d.expiry)-pd.Timestamp(datetime.now(timezone.utc).date())).dt.days
    d['forward']=spot*np.exp((rate-div)/100*d.days/365); d['k']=d.strike/d.forward
    d=d[(d.days>0)&(d.bid>0)&(d.ask>=d.bid)&d.impliedVolatility.between(.01,4)&d.k.between(.65,1.35)&(((d.side=='Call')&(d.k>=1))|((d.side=='Put')&(d.k<1)))]
    fig=go.Figure(); rows=[]
    for expiry,g in d.groupby('expiry'):
        g=g.sort_values('k').drop_duplicates('k'); k=g.k.to_numpy(); iv=g.impliedVolatility.to_numpy(); t=g.days.iloc[0]/365
        try: a,r,n=sabr162(k,t,iv,beta)
        except Exception as e: st.warning(f'{expiry}: {e}'); continue
        fit=sabr16(k,t,a,beta,r,n); rmse=np.sqrt(np.mean((fit-iv)**2))*100; grid=np.linspace(k.min(),k.max(),80)
        fig.add_trace(go.Scatter3d(x=np.log(k),y=np.full(len(k),t),z=iv*100,mode='markers',name=expiry+' observed',marker=dict(size=3)))
        fig.add_trace(go.Scatter3d(x=np.log(grid),y=np.full(len(grid),t),z=sabr16(grid,t,a,beta,r,n)*100,mode='lines',name=expiry+' fitted'))
        rows.append(dict(expiry=expiry,alpha=a,beta=beta,rho=r,nu=n,RMSE_IV_points=rmse,strikes=len(k)))
    if not rows: st.warning('No expirations with sufficient usable quotes.'); return
    fig.update_layout(scene=dict(xaxis_title='Log strike / forward',yaxis_title='Years',zaxis_title='IV %')); plot(fig,'Observed IV and fitted SABR smiles')
    table=pd.DataFrame(rows); st.dataframe(table,hide_index=True); st.download_button('Export calibration',table.to_csv(index=False),'sabr_calibration.csv')
    st.caption(f'Underlying close {spot:.2f} at {stamp}. Provider IV may be stale; OTM two-sided quotes only. Equal-weight least squares, normalized forward, fixed beta, separate expiry fits. Not guaranteed arbitrage-free; no interpolation or Dupire calibration claimed.')


FUTURES163={'NQ':('NQ=F',.25,20.),'MNQ':('NQ=F',.25,2.),'GC':('GC=F',.1,100.),'MGC':('GC=F',.1,10.)}


def futures163_replay(d, contract, strategy, capital, risk, margin, fee, slip, fast, slow, stop_atr, max_contracts):
    ticker,tick,mult=FUTURES163[contract]
    d=d.copy().sort_index(); d=d[~d.index.duplicated()]
    d=d[['Open','High','Low','Close']].astype(float).dropna()
    if len(d)<slow+5 or not np.isfinite(d.to_numpy()).all() or (d<=0).any().any(): raise ValueError('Insufficient or invalid OHLC data')
    if (d.High<d[['Open','Close','Low']].max(axis=1)).any() or (d.Low>d[['Open','Close']].min(axis=1)).any(): raise ValueError('Invalid OHLC ranges')
    c=d.Close; prev=c.shift(); tr=pd.concat([d.High-d.Low,(d.High-prev).abs(),(d.Low-prev).abs()],axis=1).max(axis=1)
    atr=tr.rolling(14).mean().shift(); f=c.rolling(fast).mean(); s=c.rolling(slow).mean()
    if strategy=='Trend': signal=np.sign(f-s)
    elif strategy=='Mean reversion': signal=-np.sign(c-f).where((c-f).abs()>tr.rolling(14).mean(),0)
    else: signal=pd.Series(1.,index=d.index)
    signal=signal.shift().fillna(0); equity=float(capital); rows=[]
    for i,(date,bar) in enumerate(d.iterrows()):
        direction=int(signal.iloc[i]); distance=atr.iloc[i]*stop_atr; qty=0; pnl=0.; gross=0.; cost=0.; stopped=False
        if i>=slow and direction and np.isfinite(distance) and distance>0 and equity>0:
            distance=math.ceil(distance/tick)*tick
            unitrisk=distance*mult+2*(fee+slip*tick*mult)
            qty=max(0,min(max_contracts,int(equity*risk/unitrisk),int(equity/margin)))
            if qty:
                entry=bar.Open; stop=entry-direction*distance
                stopped=bool(bar.Low<=stop if direction>0 else bar.High>=stop)
                exitprice=stop if stopped else bar.Close
                gross=direction*(exitprice-entry)*mult*qty; cost=2*(fee+slip*tick*mult)*qty; pnl=gross-cost
        equity+=pnl; rows.append((date,direction,qty,gross,cost,pnl,equity,stopped))
    out=pd.DataFrame(rows,columns=['date','direction','contracts','gross','cost','pnl','equity','stopped']).set_index('date')
    out['drawdown']=out.equity-np.maximum(capital,out.equity.cummax()); return out.iloc[slow:]


def futures163_ui():
    st.header('Advanced futures backtesting'); st.caption('V16.3 | Daily open-to-close research | No live orders')
    st.info('NQ/MNQ and GC/MGC share parent continuous futures price proxies. Micro contract fills, actual expiry rolls, exchange margin and intraday execution are not modeled.')
    a,b,c=st.columns(3); nq=a.selectbox('Nasdaq contract',['MNQ','NQ']); gc=b.selectbox('Gold contract',['MGC','GC']); strategy=c.selectbox('Strategy',['Trend','Mean reversion','Long benchmark'])
    a,b,c=st.columns(3); capital=a.number_input('Total starting capital ($)',1000.,10000000.,50000.); risk=b.slider('Risk per session / sleeve (%)',.1,5.,1.)/100; maxq=c.number_input('Max contracts per sleeve',1,100,5)
    a,b,c=st.columns(3); fast=a.slider('Fast lookback',5,30,10); slow=b.slider('Slow lookback',31,120,50); stop=c.slider('Stop distance (ATR)',.5,5.,2.)
    a,b,c=st.columns(3); fee=a.number_input('Commission per contract per side ($)',0.,50.,2.); slip=b.number_input('Slippage ticks per side',0,20,1); margin=c.number_input('Assumed margin per contract ($)',100.,100000.,5000.)
    st.caption('Equal capital sleeves; no cross-margin. Signals and ATR use prior closes only. Entries at daily open, exits at stop or close; fixed adverse slippage on both sides. Margin is a user assumption, not broker margin.')
    if not st.button('Run futures comparison',key='mm163_run'): return
    try:
        data={k:research16_prices(FUTURES163[k][0]) for k in [nq,gc]}
        for k,d in data.items(): d.index=pd.DatetimeIndex(d.index).tz_localize(None).normalize(); data[k]=d
        common=data[nq].index.intersection(data[gc].index).sort_values()
        results={k:futures163_replay(data[k].loc[common],k,strategy,capital/2,risk,margin,fee,slip,fast,slow,stop,maxq) for k in [nq,gc]}
    except Exception as e: st.error(str(e)); return
    pnl=pd.DataFrame({k:v.pnl for k,v in results.items()}); pnl['Combined']=pnl.sum(axis=1); eq=pnl.cumsum(); dd=eq['Combined']-eq['Combined'].cummax().clip(lower=0)
    def plot(fig,title):
        fig.update_layout(template='plotly_dark',title=title,paper_bgcolor='#101c2a',plot_bgcolor='#101c2a',height=370); st.plotly_chart(fig,use_container_width=True)
    a,b,c=st.columns(3); a.metric('Net P&L',f'${pnl.Combined.sum():,.2f}'); b.metric('Maximum drawdown',f'${-dd.min():,.2f}'); c.metric('Total modeled costs',f'${sum(v.cost.sum() for v in results.values()):,.2f}')
    fig=go.Figure(); colors=['#61a8ff','#e5b76c','#ffffff']
    for k,color in zip(eq.columns,colors): fig.add_scatter(x=eq.index,y=eq[k],name=k,line=dict(color=color))
    plot(fig,'Comparative cumulative net P&L ($)'); plot(go.Figure(go.Scatter(x=dd.index,y=dd,fill='tozeroy',line=dict(color='#f16c79'))),'Combined drawdown ($)')
    monthly=pnl.resample('MS').sum(); annual=pnl.groupby(pnl.index.year).sum()
    plot(go.Figure(go.Bar(x=monthly.index,y=monthly.Combined,marker_color=np.where(monthly.Combined>=0,'#36c99a','#f16c79'))),'Monthly net P&L ($)')
    st.dataframe(annual); plot(go.Figure(go.Histogram(x=pnl.Combined,nbinsx=40)),'Daily net P&L distribution ($)')
    stats=[]
    for k,v in results.items():
        trades=v.loc[v.contracts>0,'pnl']; losses=-trades[trades<0].sum(); stats.append({'Contract':k,'Sessions traded':len(trades),'Win rate %':100*(trades>0).mean(),'Net P&L':trades.sum(),'Profit factor':trades[trades>0].sum()/losses if losses>0 else np.nan,'Costs':v.cost.sum(),'Max drawdown':-v.drawdown.min()})
    st.dataframe(pd.DataFrame(stats),hide_index=True); st.caption('Win rate is per traded session, not per individual fill. Undefined profit factors are blank. Partial calendar periods included. No out-of-sample validation; stop fills may be optimistic and losses can exceed risk budgets.')
    ledger=pd.concat(results,names=['contract','date']); st.download_button('Export session ledger',ledger.to_csv(),'futures_session_ledger.csv'); st.download_button('Export comparative P&L',pnl.to_csv(),'futures_comparison.csv')


def diagnostics164_stats(x, periods=252, lag=5):
    from scipy.stats import norm
    x=np.asarray(x,dtype=float); n=len(x); mu=x.mean(); sd=x.std(ddof=1); z=x-mu
    l=min(lag,n-1); v=np.dot(z,z)/n
    for k in range(1,l+1): v+=2*(1-k/(l+1))*np.dot(z[k:],z[:-k])/n
    se=np.sqrt(max(v,0)/n); t=mu/se if se>0 else np.nan
    downside=np.sqrt(np.mean(np.minimum(x,0)**2)); loss=-x[x<0].sum(); active=x[x!=0]
    return {'Mean daily P&L':mu,'Daily P&L volatility':sd,'HAC z statistic':t,'Two-sided asymptotic p-value':2*norm.sf(abs(t)),'HAC 95% lower':mu-1.96*se,'HAC 95% upper':mu+1.96*se,'Annualized P&L Sharpe proxy':mu/sd*np.sqrt(periods) if sd>0 else np.nan,'Annualized P&L Sortino proxy':mu/downside*np.sqrt(periods) if downside>0 else np.nan,'Profit factor':x[x>0].sum()/loss if loss>0 else np.nan,'Positive nonzero days %':100*np.mean(active>0) if len(active) else np.nan}


def diagnostics164_bootstrap(x,horizon,runs,block,seed):
    x=np.asarray(x,float); rng=np.random.default_rng(seed); starts=rng.integers(0,len(x),size=(runs,math.ceil(horizon/block)))
    idx=(starts[:,:,None]+np.arange(block))%len(x); paths=x[idx.reshape(runs,-1)[:,:horizon]].cumsum(axis=1)
    return np.column_stack([np.zeros(runs),paths])


def diagnostics164_ui():
    st.header('Statistical strategy diagnostics'); st.caption('V16.4 | After-cost daily P&L research')
    st.info('Upload the comparative P&L CSV exported by Advanced futures backtesting. No fabricated performance data. Each row must represent one trading session, including zero-P&L sessions.')
    file=st.file_uploader('Comparative P&L CSV',type=['csv'],key='mm164_csv')
    if file is None: return
    try:
        d=pd.read_csv(file,index_col=0); d.index=pd.to_datetime(d.index,errors='raise'); d=d.sort_index(); d=d.apply(pd.to_numeric,errors='raise')
        if d.index.has_duplicates or d.index.isna().any() or len(d)<40 or not np.isfinite(d.to_numpy()).all() or not len(d.columns): raise ValueError('Require at least 40 unique dated sessions with finite numeric P&L.')
    except Exception as e: st.error(str(e)); return
    col=st.selectbox('P&L series',list(d.columns),index=list(d.columns).index('Combined') if 'Combined' in d else 0); x=d[col]; capital=st.number_input('Reference starting capital ($)',100.,1e9,50000.,key='mm164_cap'); lag=st.slider('HAC lag',0,min(30,len(x)-1),5); periods=st.number_input('Sessions per year',1,366,252)
    def plot(fig,title):
        fig.update_layout(template='plotly_dark',title=title,paper_bgcolor='#101c2a',plot_bgcolor='#101c2a',height=360); st.plotly_chart(fig,use_container_width=True)
    eq=x.cumsum(); dd=eq-eq.cummax().clip(lower=0); monthly=x.groupby(x.index.to_period('M')).sum(); annual=x.groupby(x.index.year).sum(); a,b,c=st.columns(3); a.metric('Net P&L',f'${x.sum():,.2f}'); b.metric('Maximum drawdown',f'${-dd.min():,.2f}'); c.metric('Positive observed months',f'{(monthly>0).sum()}/{len(monthly)}')
    plot(go.Figure(go.Scatter(x=eq.index,y=eq,fill='tozeroy')),'Cumulative net P&L'); plot(go.Figure(go.Scatter(x=dd.index,y=dd,fill='tozeroy',line=dict(color='#f16c79'))),'Drawdown ($)')
    st.subheader('Monthly P&L calendar'); cal=pd.DataFrame({'year':monthly.index.year,'month':monthly.index.month,'pnl':monthly.values}).pivot(index='year',columns='month',values='pnl').reindex(columns=range(1,13)); m=cal.to_numpy(); bound=max(1,np.nanmax(abs(m))); fig=go.Figure(go.Heatmap(z=m,x=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'],y=cal.index.astype(str),zmin=-bound,zmax=bound,colorscale=[[0,'#b84050'],[.5,'#101c2a'],[1,'#36c99a']],text=[[f'{v:,.0f}' if np.isfinite(v) else '' for v in row] for row in m],texttemplate='%{text}')); plot(fig,'Monthly net P&L ($)'); plot(go.Figure(go.Bar(x=annual.index.astype(str),y=annual,marker_color=np.where(annual>=0,'#36c99a','#f16c79'))),'Annual P&L ($)'); st.caption('Partial months and years included; missing months are blank.')
    stats=diagnostics164_stats(x,periods,lag); st.dataframe(pd.DataFrame({'Metric':list(stats),'Value':list(stats.values())}),hide_index=True); st.caption('HAC normal approximation tests mean daily dollar P&L, not a guaranteed edge. P&L Sharpe/Sortino are proxies, not compounded account-return ratios. No correction for strategy selection or multiple testing.')
    plot(go.Figure(go.Histogram(x=x,nbinsx=40)),'Daily P&L distribution'); lags=list(range(1,min(30,len(x)//3)+1)); plot(go.Figure(go.Bar(x=lags,y=[x.autocorr(k) for k in lags])),'Daily P&L autocorrelation'); corr=d.drop(columns=['Combined'],errors='ignore').corr();
    if len(corr): plot(go.Figure(go.Heatmap(z=corr.values,x=corr.columns,y=corr.index,zmin=-1,zmax=1,colorscale='RdBu')),'Strategy / sleeve P&L correlation')
    st.subheader('Kelly growth surface'); wins=x[x>0]; losses=-x[x<0]
    if len(wins) and len(losses):
        p=len(wins)/(len(wins)+len(losses)); b=wins.mean()/losses.mean(); f=np.linspace(0,.95,60); probs=np.linspace(.01,.99,60); F,P=np.meshgrid(f,probs); growth=P*np.log1p(F*b)+(1-P)*np.log1p(-F); k=max(0,min(.95,p-(1-p)/b)); st.metric('Binary-model Kelly fraction (capped at 95%)',f'{k:.2%}'); fig=go.Figure(go.Surface(x=f,y=probs,z=growth,colorscale='Viridis')); fig.update_layout(scene=dict(xaxis_title='Fraction',yaxis_title='Win probability',zaxis_title='Expected log growth')); plot(fig,'Binary payoff Kelly surface')
    else: st.warning('Kelly requires both positive and negative observations.')
    st.caption('Binary approximation uses average winning and losing nonzero days; ignores variable losses, estimation uncertainty and dependence. Not a recommended allocation.')
    st.subheader('Circular block bootstrap'); a,b,c=st.columns(3); horizon=a.slider('Forecast sessions',20,366,252); runs=b.selectbox('Paths',[1000,2000,5000,10000],index=1); block=c.slider('Block length',1,min(30,len(x)),5); paths=diagnostics164_bootstrap(x,horizon,runs,block,164); q=np.percentile(paths,[5,50,95],axis=0); final=paths[:,-1]; draw=paths-np.maximum.accumulate(paths,axis=1); a,b,c=st.columns(3); a.metric('Simulated loss frequency',f'{np.mean(final<0):.2%}'); b.metric('Median terminal P&L',f'${np.median(final):,.0f}'); c.metric('5th percentile terminal P&L',f'${q[0,-1]:,.0f}'); fig=go.Figure()
    for row in paths[:80]: fig.add_scatter(y=row,mode='lines',line=dict(width=.6,color='rgba(54,201,154,.15)'),showlegend=False)
    for row,name in zip(q,['5th percentile','Median','95th percentile']): fig.add_scatter(y=row,name=name)
    plot(fig,'Bootstrap cumulative P&L paths'); st.write({'95th percentile maximum drawdown ($)':float(np.percentile(-draw.min(axis=1),95)),'Paths crossing reference capital loss (%)':float(100*np.mean(paths.min(axis=1)<=-capital))}); st.caption('Fixed-dollar historical P&L resampling, not a forward probability guarantee. Circular blocks preserve some local dependence but assume historical conditions recur; no compounding or margin liquidation modeled.')
    st.download_button('Export diagnostics',pd.Series(stats).to_csv(),'strategy_diagnostics.csv'); st.download_button('Export bootstrap percentiles',pd.DataFrame(q.T,columns=['p05','median','p95']).to_csv(index_label='session'),'bootstrap_percentiles.csv')


def strategy17_run(close, fast, slow, fee, exposure, target, split=.7, periods=252):
    close=pd.Series(close,dtype=float).sort_index()
    if len(close)<slow+100 or close.index.has_duplicates or not np.isfinite(close).all() or (close<=0).any() or not 1<=fast<slow: raise ValueError('Invalid prices or insufficient history for selected windows.')
    r=close.pct_change(); trend=(close.rolling(fast).mean()>close.rolling(slow).mean()).astype(float)
    momentum=(close.pct_change(fast)>0).astype(float)
    z=(close-close.rolling(slow).mean())/close.rolling(slow).std().replace(0,np.nan)
    reversal=(z<-.5).astype(float)
    signals=pd.DataFrame({'Trend':trend,'Momentum':momentum,'Mean reversion':reversal,'Ensemble':(trend+momentum+reversal)/3,'Benchmark':1.},index=close.index)
    vol=r.rolling(slow).std()*np.sqrt(periods)
    scale=(target/vol.replace(0,np.nan)).clip(upper=exposure).fillna(0)
    # Signal at close t-2, rebalance at close t-1, earn close-to-close return t.
    weights=signals.mul(scale,axis=0).shift(2).iloc[slow+2:].fillna(0)
    weights['Benchmark']=exposure
    returns=r.reindex(weights.index)
    net=pd.DataFrame(index=weights.index,columns=weights.columns,dtype=float)
    for col in weights:
        prev=0.; drift=0.
        for t,w in weights[col].items():
            rr=float(returns.loc[t]); cost=abs(w-drift)*fee/10000
            net.loc[t,col]=(1-cost)*(1+w*rr)-1
            drift=w*(1+rr)/(1+w*rr)
    cut=int(len(net)*split)
    if min(cut,len(net)-cut)<30: raise ValueError('Insufficient training or holdout observations.')
    return net,weights,cut


def strategy17_ui():
    st.header('Quantitative strategy development'); st.caption('V17.0 | Integrated long-only research | No order execution')
    st.info('Configure rules before evaluating the holdout. Repeatedly tuning against the holdout invalidates its independence.')
    with st.form('strategy17_form'):
        symbol=st.selectbox('Instrument',[*FX.values(),'SPY','QQQ','GLD','AAPL','NVDA'])
        a,b,c=st.columns(3); fast=a.number_input('Fast window',2,60,10); slow=b.number_input('Slow window',10,150,40); fee=c.number_input('One-way cost (bps)',0.,100.,10.)
        a,b,c=st.columns(3); exposure=a.slider('Maximum exposure',.05,1.,.8); target=b.slider('Annual volatility target',.05,1.,.2); split=c.slider('Training fraction',.5,.8,.7)
        capital=st.number_input('Reference capital ($)',100.,1e8,25000.); run=st.form_submit_button('Run strategy research')
    if run:
        try:
            d=research16_prices(symbol); periods=252
            net,w,cut=strategy17_run(d.Close,fast,slow,fee,exposure,target,split,periods)
            st.session_state['strategy17_result']=(net,w,cut,dict(symbol=symbol,fast=fast,slow=slow,fee_bps=fee,exposure=exposure,target=target,split=split,capital=capital,periods=periods))
        except Exception as e: st.error(str(e)); return
    if 'strategy17_result' not in st.session_state: return
    net,w,cut,cfg=st.session_state['strategy17_result']; st.write('Last completed run',cfg)
    def chart(fig,title):
        fig.update_layout(template='plotly_dark',title=title,paper_bgcolor='#101c2a',plot_bgcolor='#101c2a',height=390); st.plotly_chart(fig,use_container_width=True)
    rows=[]
    for label,d in [('Training',net.iloc[:cut]),('Holdout',net.iloc[cut:])]:
        for col,x in d.items():
            eq=(1+x).cumprod(); dd=eq/eq.cummax().clip(lower=1)-1; sd=x.std(); downside=np.sqrt(np.mean(np.minimum(x,0)**2)); rows.append(dict(Sample=label,Strategy=col,Return=eq.iloc[-1]-1,Sharpe=x.mean()/sd*np.sqrt(cfg['periods']) if sd>0 else np.nan,Sortino=x.mean()/downside*np.sqrt(cfg['periods']) if downside>0 else np.nan,Drawdown=dd.min()))
    st.dataframe(pd.DataFrame(rows),hide_index=True)
    sample=st.radio('Chart sample',['Holdout','Training','Full'],horizontal=True); d=net.iloc[cut:] if sample=='Holdout' else net.iloc[:cut] if sample=='Training' else net
    eq=(1+d).cumprod(); fig=go.Figure()
    for col in eq: fig.add_scatter(x=eq.index,y=eq[col]*cfg['capital'],name=col)
    chart(fig,'Comparative account equity ($)'); fig=go.Figure()
    for col in eq: fig.add_scatter(x=eq.index,y=100*(eq[col]/eq[col].cummax().clip(lower=1)-1),name=col)
    chart(fig,'Drawdown (%)'); corr=d.corr(); chart(go.Figure(go.Heatmap(z=corr.values,x=corr.columns,y=corr.index,zmin=-1,zmax=1,colorscale='RdBu')),'Net return correlation')
    chosen=st.selectbox('Diagnostics strategy',list(d.columns)); x=d[chosen]; st.write('HAC mean-return diagnostics (return units)',diagnostics164_stats(x,cfg['periods']))
    monthly=(1+x).groupby(x.index.to_period('M')).prod()-1; chart(go.Figure(go.Bar(x=monthly.index.astype(str),y=monthly*100,marker_color=np.where(monthly>=0,'#36c99a','#f16c79'))),'Monthly return (%)')
    st.caption('Close-to-close execution proxy with two-bar signal lag, proportional costs and volatility scaling. No leverage, shorting, dividends, intraday fills or market impact. Benchmark has fixed exposure. Holdout is chronological, not independently validated.')
    st.download_button('Export net returns',net.to_csv(),'strategy17_returns.csv'); st.download_button('Export exposure history',w.to_csv(),'strategy17_exposure.csv'); st.download_button('Export configuration',json.dumps(cfg,indent=2),'strategy17_config.json')


def optimization171_run(close, fasts, slows, fee, exposure, target, split, periods, strategy, objective):
    close=pd.Series(close,dtype=float).sort_index()
    pairs=[(int(f),int(s)) for f in fasts for s in slows if f<s]
    if not pairs or len(pairs)>100: raise ValueError('Select 1–100 valid parameter combinations.')
    warm=max(s for f,s in pairs)+2
    common=close.index[warm:]; cut=int(len(common)*split)
    if min(cut,len(common)-cut)<30: raise ValueError('Insufficient common history.')
    # Only training prices are supplied during selection.
    train_close=close.iloc[:warm+cut]
    def score(x):
        eq=(1+x).cumprod(); sd=x.std(); dd=(eq/eq.cummax().clip(lower=1)-1).min()
        return dict(Return=float(eq.iloc[-1]-1),Sharpe=float(x.mean()/sd*np.sqrt(periods)) if sd>0 else np.nan,Drawdown=float(dd))
    rows=[]
    for f,s in pairs:
        # V17 runner requires an internal split; it is ignored here.
        net,_,_=strategy17_run(train_close,f,s,fee,exposure,target,.7,periods)
        x=net[strategy].reindex(common[:cut]); rows.append(dict(Fast=f,Slow=s,**score(x)))
    table=pd.DataFrame(rows).sort_values(objective,ascending=False,na_position='last').reset_index(drop=True)
    if not np.isfinite(table.loc[0,objective]): raise ValueError('No finite training score.')
    f,s=int(table.loc[0,'Fast']),int(table.loc[0,'Slow'])
    net,_,_=strategy17_run(close,f,s,fee,exposure,target,split,periods)
    selected=net[[strategy,'Benchmark']].reindex(common)
    costs=[]
    for c in sorted(set([0.,float(fee),float(fee)*2,float(fee)*3])):
        n,_,_=strategy17_run(close,f,s,c,exposure,target,split,periods)
        costs.append(dict(Cost_bps=c,**score(n[strategy].reindex(common[cut:]))))
    return table,selected,cut,pd.DataFrame(costs),score(selected[strategy].iloc[cut:])


def optimization171_ui():
    st.header('Quantitative strategy optimization'); st.caption('V17.1 | Training-only grid search | Research only')
    st.info('All candidates use identical evaluation dates. Only the training winner is evaluated on the holdout. Repeated holdout inspection can still cause selection bias.')
    with st.form('opt171_form'):
        symbol=st.selectbox('Instrument',[*FX.values(),'SPY','QQQ','GLD','AAPL','NVDA'])
        strategy=st.selectbox('Strategy',['Ensemble','Trend','Momentum','Mean reversion']); objective=st.selectbox('Training objective',['Sharpe','Return','Drawdown'])
        fasts=st.multiselect('Fast windows',[5,10,15,20,25,30,40,50,60],default=[5,10,20,30]); slows=st.multiselect('Slow windows',[20,30,40,50,60,80,100,120,150],default=[40,60,80,100])
        a,b,c=st.columns(3); fee=a.number_input('One-way cost (bps)',0.,100.,10.); exposure=b.slider('Exposure cap',.05,1.,.8); target=c.slider('Volatility target',.05,1.,.2)
        split=st.slider('Training fraction',.5,.8,.7); run=st.form_submit_button('Optimize strategy')
    if run:
        try:
            with st.spinner('Evaluating training grid...'):
                d=research16_prices(symbol); result=optimization171_run(d.Close,fasts,slows,fee,exposure,target,split,252,strategy,objective)
            st.session_state['opt171_result']=(result,dict(symbol=symbol,strategy=strategy,objective=objective,fee=fee,exposure=exposure,target=target,split=split))
        except Exception as e: st.error(str(e)); return
    if 'opt171_result' not in st.session_state: return
    (table,net,cut,costs,hold),cfg=st.session_state['opt171_result']; st.write('Last completed configuration',cfg)
    a,b,c=st.columns(3); a.metric('Winning fast window',int(table.iloc[0].Fast)); b.metric('Winning slow window',int(table.iloc[0].Slow)); c.metric('Holdout return',f"{hold['Return']:.2%}")
    def chart(fig,title):
        fig.update_layout(template='plotly_dark',title=title,paper_bgcolor='#101c2a',height=420); st.plotly_chart(fig,use_container_width=True)
    grid=table.pivot(index='Slow',columns='Fast',values=cfg['objective']); chart(go.Figure(go.Surface(x=grid.columns,y=grid.index,z=grid.values,connectgaps=False,colorscale='Viridis')),'Training optimization surface')
    chart(go.Figure(go.Heatmap(x=grid.columns,y=grid.index,z=grid.values,colorscale='Viridis')),'Training sensitivity heatmap')
    st.subheader('Training leaderboard'); st.dataframe(table,hide_index=True); st.write('Selected strategy holdout metrics',hold)
    fig=go.Figure(); eq=(1+net.iloc[cut:]).cumprod()
    for col in eq: fig.add_scatter(x=eq.index,y=eq[col],name=col)
    chart(fig,'Holdout growth of $1'); st.subheader('Holdout cost sensitivity (diagnostic only)'); st.dataframe(costs,hide_index=True)
    st.caption('Do not select a new winner using holdout results. Daily close execution proxy, long-only, no market impact. Missing grid cells are invalid combinations.')
    st.download_button('Export training leaderboard',table.to_csv(index=False),'optimization171_grid.csv'); st.download_button('Export selected returns',net.to_csv(),'optimization171_returns.csv'); st.download_button('Export cost sensitivity',costs.to_csv(index=False),'optimization171_costs.csv'); st.download_button('Export configuration',json.dumps(dict(cfg,fast=int(table.iloc[0].Fast),slow=int(table.iloc[0].Slow)),indent=2),'optimization171_config.json')


def walkforward172_run(close, fasts, slows, fee, exposure, target, periods, strategy, objective, train=252, test=63, expanding=False):
    close=pd.Series(close,dtype=float).sort_index()
    pairs=sorted(set((int(f),int(s)) for f in fasts for s in slows if 1<=f<s))
    if not pairs or len(pairs)>100 or train<60 or test<10 or not 0<exposure<=1 or not 0<=fee<=100 or target<=0: raise ValueError('Invalid configuration.')
    if close.index.has_duplicates or not np.isfinite(close).all() or (close<=0).any(): raise ValueError('Invalid price series.')
    warm=max(s for f,s in pairs)+2
    r=close.pct_change(); candidates={}
    for f,s in pairs:
        trend=(close.rolling(f).mean()>close.rolling(s).mean()).astype(float)
        mom=(close.pct_change(f)>0).astype(float)
        z=(close-close.rolling(s).mean())/close.rolling(s).std().replace(0,np.nan)
        rev=(z<-.5).astype(float)
        signal={'Trend':trend,'Momentum':mom,'Mean reversion':rev,'Ensemble':(trend+mom+rev)/3}[strategy]
        candidates[f,s]=(signal*(target/(r.rolling(s).std()*np.sqrt(periods)).replace(0,np.nan)).clip(upper=exposure).fillna(0)).shift(2).fillna(0)
    def execute(w, rr, drift=0.):
        out=[]
        for a,b in zip(w,rr):
            out.append((1-abs(a-drift)*fee/10000)*(1+a*b)-1)
            drift=a*(1+b)/(1+a*b)
        return pd.Series(out,index=rr.index),drift
    def stats(x):
        eq=(1+x).cumprod(); sd=x.std()
        return {'Return':float(eq.iloc[-1]-1),'Sharpe':float(x.mean()/sd*np.sqrt(periods)) if sd>1e-12 else np.nan,'Drawdown':float((eq/eq.cummax().clip(lower=1)-1).min())}
    rows=[]; chunks=[]; drift=base_drift=bench_drift=0.; fixed=None
    for start in range(warm+train+1,len(close)-test+1,test):
        left=warm if expanding else start-train-1; end=start+test
        rr=r.iloc[left:start-1]; scores=[]
        for pair,w in candidates.items():
            x,_=execute(w.iloc[left:start-1],rr); score=stats(x)[objective]
            if np.isfinite(score): scores.append((score,pair))
        if not scores: raise ValueError('No finite training score in fold.')
        score,pair=max(scores,key=lambda a:a[0]); fixed=pair if fixed is None else fixed
        rr=r.iloc[start:end]; w=candidates[pair].iloc[start:end]
        x,drift=execute(w,rr,drift); y,base_drift=execute(candidates[fixed].iloc[start:end],rr,base_drift); b,bench_drift=execute(np.full(len(rr),exposure),rr,bench_drift)
        chunks.append(pd.DataFrame({'Walk forward':x,'Fixed parameters':y,'Benchmark':b,'Exposure':w,'Fold':len(rows)+1}))
        rows.append(dict(Fold=len(rows)+1,Train_start=str(close.index[left]),Train_end=str(close.index[start-2]),Test_start=str(close.index[start]),Test_end=str(close.index[end-1]),Fast=pair[0],Slow=pair[1],Training_score=score,**stats(x)))
    if not chunks: raise ValueError('Insufficient history for a complete training and test window.')
    return pd.DataFrame(rows),pd.concat(chunks),fixed


def walkforward172_ui():
    st.header('Walk-forward optimization and validation'); st.caption('V17.2 | Sequential out-of-sample research')
    with st.form('wf172_form'):
        symbol=st.selectbox('Instrument',[*FX.values(),'SPY','QQQ','GLD','AAPL','NVDA']); strategy=st.selectbox('Strategy',['Ensemble','Trend','Momentum','Mean reversion']); objective=st.selectbox('Training objective',['Sharpe','Return','Drawdown'])
        fasts=st.multiselect('Fast windows',[5,10,15,20,30,40],default=[5,10,20]); slows=st.multiselect('Slow windows',[20,40,60,80,100,120],default=[40,60,80])
        a,b,c=st.columns(3); train=a.number_input('Training sessions',60,500,252); test=b.number_input('Test sessions',10,126,63); mode=c.selectbox('Window type',['Rolling','Expanding'])
        a,b,c=st.columns(3); fee=a.number_input('One-way cost (bps)',0.,100.,10.); exposure=b.slider('Exposure cap',.05,1.,.8); target=c.slider('Volatility target',.05,1.,.2)
        run=st.form_submit_button('Run walk-forward validation')
    if run:
        try:
            cfg=dict(symbol=symbol,strategy=strategy,objective=objective,fasts=fasts,slows=slows,train=train,test=test,mode=mode,fee=fee,exposure=exposure,target=target)
            with st.spinner('Optimizing sequential windows...'):
                result=walkforward172_run(research16_prices(symbol).Close,fasts,slows,fee,exposure,target,252,strategy,objective,train,test,mode=='Expanding')
            st.session_state['wf172_result']=(result,cfg)
        except Exception as e: st.error(str(e)); return
    if 'wf172_result' not in st.session_state: return
    (folds,net,fixed),cfg=st.session_state['wf172_result']; st.write('Last completed configuration',cfg)
    returns=net[['Walk forward','Fixed parameters','Benchmark']]; eq=(1+returns).cumprod(); dd=eq/eq.cummax().clip(lower=1)-1
    a,b,c=st.columns(3); a.metric('Completed folds',len(folds)); b.metric('Stitched OOS return',f"{eq['Walk forward'].iloc[-1]-1:.2%}"); c.metric('Maximum drawdown',f"{dd['Walk forward'].min():.2%}")
    def chart(fig,title):
        fig.update_layout(template='plotly_dark',title=title,paper_bgcolor='#101c2a',height=390); st.plotly_chart(fig,use_container_width=True)
    for data,title in [(eq,'Stitched out-of-sample growth of $1'),(dd*100,'Out-of-sample drawdown (%)')]:
        fig=go.Figure()
        for col in data: fig.add_scatter(x=data.index,y=data[col],name=col)
        chart(fig,title)
    fig=go.Figure()
    for col in ['Fast','Slow']: fig.add_scatter(x=folds.Fold,y=folds[col],name=col,mode='lines+markers')
    chart(fig,'Parameter stability by fold'); chart(go.Figure(go.Bar(x=folds.Fold,y=folds.Return*100,marker_color=np.where(folds.Return>=0,'#36c99a','#f16c79'))),'Test return by fold (%)')
    st.dataframe(folds,hide_index=True); st.write('First-fold fixed parameters',fixed)
    st.caption('Only complete test folds are included. Training scores start from cash; stitched test portfolios carry drifted exposure across folds and pay turnover costs. Signals lag two bars. Repeated tuning of the overall experiment can still overfit. No dividends, leverage or market impact.')
    st.download_button('Export folds',folds.to_csv(index=False),'walkforward172_folds.csv'); st.download_button('Export stitched returns',net.to_csv(),'walkforward172_returns.csv'); st.download_button('Export configuration',json.dumps(cfg,indent=2),'walkforward172_config.json')


def ml173_run(data, split=.7, threshold=.55, fee=10., exposure=.8, periods=252):
    from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.metrics import accuracy_score, balanced_accuracy_score, roc_auc_score, brier_score_loss, confusion_matrix
    from sklearn.inspection import permutation_importance
    d=data.sort_index().copy(); d=d.loc[~d.index.duplicated(keep='last')]
    c=d.Close.astype(float); o=d.Open.astype(float); r=c.pct_change()
    X=pd.DataFrame({'Return 1':r,'Momentum 5':c.pct_change(5),'Momentum 20':c.pct_change(20),'Volatility 10':r.rolling(10).std(),'Volatility 20':r.rolling(20).std(),'MA deviation':c/c.rolling(20).mean()-1,'Daily range':(d.High-d.Low)/c,'Open gap':o/c.shift(1)-1,'Volume ratio':d.Volume/d.Volume.rolling(20).mean()-1})
    # Features at close t; enter open t+1, exit open t+2.
    future=o.shift(-2)/o.shift(-1)-1
    frame=X.assign(realized=future).replace([np.inf,-np.inf],np.nan).dropna()
    n=int(len(frame)*split); train=frame.iloc[:n-2]; test=frame.iloc[n:]
    if len(train)<80 or len(test)<30: raise ValueError('Need at least 80 training and 30 test observations after warm-up and purge.')
    cols=list(X.columns); xt=train[cols]; xv=test[cols]; yt=(train.realized>0).astype(int); yv=(test.realized>0).astype(int)
    if yt.nunique()<2: raise ValueError('Training labels must contain both directions.')
    models={'Logistic regression':make_pipeline(StandardScaler(),LogisticRegression(max_iter=1000)), 'Random Forest':RandomForestClassifier(n_estimators=150,max_depth=5,min_samples_leaf=10,random_state=42,n_jobs=1), 'Gradient Boosting':GradientBoostingClassifier(n_estimators=80,max_depth=2,min_samples_leaf=10,random_state=42)}
    rr=test.realized.to_numpy(); net=pd.DataFrame(index=test.index); probs=net.copy(); weights=net.copy(); metrics=[]; importance={}; matrices={}
    def execute(w):
        drift=0.; out=[]
        for a,b in zip(w,rr):
            out.append((1-abs(a-drift)*fee/10000)*(1+a*b)-1); drift=a*(1+b)/(1+a*b)
        return np.array(out)
    def performance(x):
        eq=np.cumprod(1+x); dd=eq/np.maximum.accumulate(np.r_[1.,eq])[1:]-1
        return {'Net return':eq[-1]-1,'Sharpe':np.mean(x)/np.std(x,ddof=1)*np.sqrt(periods) if np.std(x)>1e-12 else np.nan,'Drawdown':dd.min()}
    for name,model in models.items():
        model.fit(xt,yt); p=model.predict_proba(xv)[:,1]; pred=(p>=.5).astype(int); w=np.where(p>=threshold,exposure,0.)
        probs[name]=p; weights[name]=w; net[name]=execute(w)
        metrics.append({'Model':name,'Accuracy':accuracy_score(yv,pred),'Balanced accuracy':balanced_accuracy_score(yv,pred) if yv.nunique()==2 else np.nan,'ROC AUC':roc_auc_score(yv,p) if yv.nunique()==2 else np.nan,'Brier':brier_score_loss(yv,p),'Exposure days':np.mean(w>0),**performance(net[name].to_numpy())})
        importance[name]=permutation_importance(model,xv,yv,scoring='neg_brier_score',n_repeats=5,random_state=42,n_jobs=1).importances_mean
        matrices[name]=confusion_matrix(yv,pred,labels=[0,1])
    net['Long benchmark']=execute(np.full(len(rr),exposure)); net['Cash']=0.
    for name in ['Long benchmark','Cash']: metrics.append({'Model':name,**performance(net[name].to_numpy())})
    return pd.DataFrame(metrics),net,probs,weights,pd.DataFrame(importance,index=cols),matrices,yv,train.index[-1]


def ml173_ui():
    st.header('Machine learning strategy construction'); st.caption('V17.3 | Chronological classification and simulated trading')
    with st.form('ml173_form'):
        symbol=st.selectbox('Instrument',[*FX.values(),'SPY','QQQ','GLD','AAPL','NVDA'])
        a,b,c=st.columns(3); split=a.slider('Training fraction',.5,.8,.7); threshold=b.slider('Long probability threshold',.5,.9,.55); fee=c.number_input('One-way cost (bps)',0.,100.,10.)
        exposure=st.slider('Exposure cap',.05,1.,.8); run=st.form_submit_button('Train and evaluate models')
    if run:
        try:
            cfg=dict(symbol=symbol,split=split,threshold=threshold,fee=fee,exposure=exposure)
            with st.spinner('Training models and evaluating holdout...'):
                result=ml173_run(research16_prices(symbol),split,threshold,fee,exposure,252)
            st.session_state['ml173_result']=(cfg,result)
        except Exception as e: st.error(str(e)); return
    if 'ml173_result' not in st.session_state: return
    cfg,(metrics,net,probs,weights,importance,matrices,y,train_end)=st.session_state['ml173_result']
    st.write('Last completed configuration',cfg); st.caption(f'Last training feature date: {train_end} | First holdout feature date: {net.index[0]} | {len(net)} holdout observations')
    st.dataframe(metrics,hide_index=True)
    def plot(fig,title):
        fig.update_layout(template='plotly_dark',title=title,paper_bgcolor='#101c2a',height=390); st.plotly_chart(fig,use_container_width=True)
    eq=(1+net).cumprod(); dd=eq/eq.cummax().clip(lower=1)-1
    for data,title in [(eq,'Holdout growth of $1'),(dd*100,'Holdout drawdown (%)'),(probs,'Predicted probability of positive open-to-open return'),(weights,'Target exposure')]:
        fig=go.Figure()
        for col in data: fig.add_scatter(x=data.index,y=data[col],name=col)
        if data is probs: fig.add_hline(y=cfg['threshold'],line_dash='dash')
        plot(fig,title)
    fig=go.Figure()
    for col in importance: fig.add_bar(x=importance.index,y=importance[col],name=col)
    fig.update_layout(barmode='group'); plot(fig,'Holdout permutation importance (Brier loss increase)')
    model=st.selectbox('Confusion matrix model',list(matrices),key='ml173_matrix'); plot(go.Figure(go.Heatmap(z=matrices[model],x=['Predicted down/flat','Predicted up'],y=['Actual down/flat','Actual up'],text=matrices[model],texttemplate='%{text}',colorscale='Blues')),'Classification at 0.50 threshold')
    st.caption('Features use close t; simulated exposure starts open t+1 and ends open t+2. Two rows purged before holdout. Models fitted once on training data only; holdout importance is descriptive, not for model selection. Probabilities are not separately calibrated. Costs include drift-adjusted turnover; no final liquidation, dividends, leverage or market impact. Dates label signal sessions, not execution sessions.')
    st.download_button('Export holdout data',pd.concat([net.add_prefix('return_'),probs.add_prefix('prob_'),weights.add_prefix('weight_'),y.rename('actual_up')],axis=1).to_csv(),'ml173_holdout.csv'); st.download_button('Export model metrics',metrics.to_csv(index=False),'ml173_metrics.csv'); st.download_button('Export configuration',json.dumps(cfg,indent=2),'ml173_config.json')


def portfolio174_run(net, cut, periods=252, cap=1., rf=0., shrink=.1, fee=10.):
    from scipy.optimize import minimize
    x=pd.DataFrame(net,dtype=float)
    n=x.shape[1]
    if n<2 or not 30<=cut<=len(x)-30 or not np.isfinite(x).all().all() or (x<=-1).any().any() or not 1/n<=cap<=1 or not 0<=shrink<=1 or not 0<=fee<=100: raise ValueError('Invalid portfolio inputs or insufficient observations.')
    train=x.iloc[:cut]; test=x.iloc[cut:]; mu=train.mean().values*periods
    raw=train.cov().values*periods; cov=(1-shrink)*raw+shrink*np.diag(np.diag(raw))+np.eye(n)*1e-10
    equal=np.ones(n)/n; bounds=[(0,cap)]*n; cons={'type':'eq','fun':lambda w:w.sum()-1}
    def var(w): return float(w@cov@w)
    def solve(fun, extra=()):
        res=minimize(fun,equal,method='SLSQP',bounds=bounds,constraints=[cons,*extra],options={'ftol':1e-12,'maxiter':500})
        if not res.success or abs(res.x.sum()-1)>1e-6 or min(res.x)<-1e-7 or max(res.x)>cap+1e-7: raise ValueError('Optimization failed: '+res.message)
        return res.x
    def parity(w):
        rc=w*(cov@w)/var(w); return np.sum((rc-1/n)**2)
    weights=pd.DataFrame({'Equal weight':equal,'Minimum variance':solve(var),'Maximum Sharpe':solve(lambda w:-(w@mu-rf)/np.sqrt(var(w))),'Risk parity (approx.)':solve(parity)},index=x.columns)
    # Feasible maximum mean under the cap, via greedy allocation.
    high=np.zeros(n); left=1.
    for i in np.argsort(-mu): high[i]=min(cap,left); left-=high[i]
    frontier=[]
    for target in np.linspace(weights['Minimum variance'].values@mu,high@mu,25):
        try:
            w=solve(var,({'type':'ineq','fun':lambda w,t=target:w@mu-t},)); frontier.append((np.sqrt(var(w)),w@mu))
        except ValueError: continue
    out={}; rows=[]; risk={}
    for name,w in weights.items():
        a=w.values; risk[name]=a*(cov@a)/var(a); drift=np.zeros(n); r=[]
        for rr in test.to_numpy():
            turnover=np.abs(a-drift).sum(); gross=1+a@rr; r.append((1-turnover*fee/10000)*gross-1); drift=a*(1+rr)/gross
        out[name]=r; eq=np.cumprod(1+np.array(r)); sd=np.std(r,ddof=1)
        rows.append({'Portfolio':name,'Training expected return':a@mu,'Training volatility':np.sqrt(var(a)),'Holdout return':eq[-1]-1,'Holdout Sharpe':(np.mean(r)-rf/periods)/sd*np.sqrt(periods) if sd>1e-12 else np.nan,'Holdout drawdown':min(eq/np.maximum.accumulate(np.r_[1.,eq])[1:]-1)})
    return weights,pd.DataFrame(risk,index=x.columns),pd.DataFrame(frontier,columns=['Volatility','Expected return']),pd.DataFrame(out,index=test.index),pd.DataFrame(rows),train.corr(),pd.DataFrame(cov,index=x.columns,columns=x.columns)


def portfolio174_ui():
    st.header('Multi-strategy portfolio optimization'); st.caption('V17.4 | Training-only allocation | Simulated strategy sleeves')
    with st.form('portfolio174_form'):
        symbol=st.selectbox('Instrument',[*FX.values(),'SPY','QQQ','GLD','AAPL','NVDA']); split=st.slider('Training fraction',.5,.8,.7)
        a,b,c=st.columns(3); cap=a.slider('Maximum sleeve weight',.25,1.,.6); shrink=b.slider('Covariance shrinkage',0.,1.,.1); rf=c.number_input('Annual risk-free rate (%)',0.,20.,0.)/100
        fee=st.number_input('Additional allocation cost (bps)',0.,100.,10.); capital=st.number_input('Reference capital ($)',100.,1e8,25000.); run=st.form_submit_button('Optimize portfolio')
    if run:
        try:
            periods=252
            net,_,cut=strategy17_run(research16_prices(symbol).Close,10,40,10.,.8,.2,split,periods)
            result=portfolio174_run(net[['Trend','Momentum','Mean reversion','Benchmark']],cut,periods,cap,rf,shrink,fee)
            st.session_state['portfolio174_result']=(result,dict(symbol=symbol,split=split,cap=cap,shrink=shrink,rf=rf,fee=fee,capital=capital))
        except Exception as e: st.error(str(e)); return
    if 'portfolio174_result' not in st.session_state: return
    (w,risk,frontier,net,metrics,corr,cov),cfg=st.session_state['portfolio174_result']; st.write('Last completed configuration',cfg)
    st.dataframe(metrics,hide_index=True); st.dataframe(w*cfg['capital']); st.caption('Initial dollar allocations by strategy sleeve')
    def plot(fig,title):
        fig.update_layout(template='plotly_dark',title=title,paper_bgcolor='#101c2a',height=400); st.plotly_chart(fig,use_container_width=True)
    fig=go.Figure(); fig.add_scatter(x=frontier.Volatility*100,y=frontier['Expected return']*100,name='Efficient frontier',mode='lines+markers'); fig.add_scatter(x=metrics['Training volatility']*100,y=metrics['Training expected return']*100,text=metrics.Portfolio,mode='markers+text',textposition='top center',name='Allocations'); fig.update_layout(xaxis_title='Annual volatility (%)',yaxis_title='Annual arithmetic mean (%)'); plot(fig,'Training efficient frontier')
    for d,title in [(w,'Capital weights'),(risk,'Variance risk contributions')]:
        fig=go.Figure();
        for col in d.index: fig.add_bar(x=d.columns,y=d.loc[col]*100,name=col)
        fig.update_layout(barmode='relative'); plot(fig,title+' (%)')
    for d,title in [(corr,'Training correlation'),(cov,'Training annualized covariance')]: plot(go.Figure(go.Heatmap(z=d.values,x=d.columns,y=d.index,colorscale='RdBu')),title)
    eq=(1+net).cumprod(); dd=eq/eq.cummax().clip(lower=1)-1
    for d,title in [(eq*cfg['capital'],'Holdout equity ($)'),(dd*100,'Holdout drawdown (%)')]:
        fig=go.Figure()
        for col in d: fig.add_scatter(x=d.index,y=d[col],name=col)
        plot(fig,title)
    st.caption('Four sleeves on one instrument, fixed 10/40 lookbacks, 80% exposure cap, 20% volatility target and 10 bps underlying strategy costs. Allocation weights fitted on training only and rebalanced daily in holdout with additional drift-adjusted sleeve costs. Fully invested across sleeves, not necessarily fully exposed to market. Risk parity is approximate under caps; covariance shrinkage is toward diagonal. No live execution or final liquidation. Shared underlying assets can limit diversification.')
    st.download_button('Export allocation weights',w.to_csv(),'portfolio174_weights.csv'); st.download_button('Export holdout returns',net.to_csv(),'portfolio174_returns.csv'); st.download_button('Export configuration',json.dumps(cfg,indent=2),'portfolio174_config.json')


def stress175_run(close, confidence=.95, split=.7, volshock=2., corrshock=.75, marketshock=-.10, periods=252):
    close=pd.Series(close,dtype=float).sort_index()
    if not .5<=split<=.8 or not .5<confidence<1 or volshock<1 or not 0<=corrshock<=1 or not -1<marketshock<=0: raise ValueError('Invalid stress settings.')
    net,weights,cut=strategy17_run(close,10,40,10.,.8,.2,split,periods)
    sleeves=['Trend','Momentum','Mean reversion','Benchmark']; net=net[sleeves]; weights=weights[sleeves]
    train=net.iloc[:cut]; test=net.iloc[cut:]; w=np.ones(len(sleeves))/len(sleeves)
    market=close.pct_change(); vol=market.rolling(20).std().shift(1)*np.sqrt(periods)
    threshold=vol.reindex(train.index).median(); trend=(close/close.rolling(40).mean()-1).shift(1)
    regime=pd.Series(np.where(vol>threshold,'High volatility',np.where(trend>=0,'Bullish','Bearish')),index=close.index).reindex(test.index)
    combined=test.assign(Portfolio=test@w); rows=[]
    for name,r in combined.items():
        loss=-r.to_numpy(); var=float(np.quantile(loss,confidence)); es=float(np.sort(loss)[-max(1,int(np.ceil((1-confidence)*len(loss)-1e-12))):].mean())
        eq=(1+r).cumprod(); rows.append({'Strategy':name,'Daily VaR':var,'Daily ES':es,'Holdout return':eq.iloc[-1]-1,'Max drawdown':(eq/eq.cummax().clip(lower=1)-1).min(),'Observations':len(r)})
    regimes=[]
    for label,group in combined.groupby(regime):
        for name,r in group.items(): regimes.append({'Regime':label,'Strategy':name,'Sessions':len(r),'Mean daily return':r.mean(),'Daily volatility':r.std(),'Win fraction':(r>0).mean()})
    cov=train.cov().to_numpy(); sd=np.sqrt(np.maximum(np.diag(cov),0)); stressed=(1-corrshock)*cov+corrshock*np.outer(sd,sd)
    scenarios=pd.DataFrame({'Scenario':['Baseline','Volatility shock','Correlation convergence','Combined shock'],'Daily volatility':[np.sqrt(w@cov@w),volshock*np.sqrt(w@cov@w),np.sqrt(w@stressed@w),volshock*np.sqrt(w@stressed@w)]})
    latest=weights.iloc[-1]; shocks=pd.DataFrame({'Exposure':latest,'Hypothetical return':latest*marketshock}); shocks.loc['Portfolio']=[latest.mean(),latest.mean()*marketshock]
    return combined,regime,pd.DataFrame(rows),pd.DataFrame(regimes),scenarios,shocks,threshold


def stress175_ui():
    st.header('Strategy stress testing and market regimes'); st.caption('V17.5 | Historical and hypothetical risk | Simulation only')
    with st.form('stress175_form'):
        symbol=st.selectbox('Instrument',[*FX.values(),'SPY','QQQ','GLD','AAPL','NVDA']); years=st.selectbox('History (years)',[2,5,10],index=1)
        a,b,c=st.columns(3); confidence=a.selectbox('Daily loss confidence',[.90,.95,.99],index=1); split=b.slider('Training fraction',.5,.8,.7); capital=c.number_input('Reference capital ($)',100.,1e8,25000.)
        a,b,c=st.columns(3); volshock=a.slider('Volatility multiplier',1.,4.,2.); corrshock=b.slider('Correlation convergence toward +1',0.,1.,.75); marketshock=c.slider('One-session market shock (%)',-50.,0.,-10.)/100
        run=st.form_submit_button('Run stress research')
    if run:
        try:
            import yfinance as yf
            d=yf.Ticker(symbol).history(period=f'{years}y',interval='1d',auto_adjust=True).dropna(subset=['Close']).iloc[:-1]
            result=stress175_run(d.Close,confidence,split,volshock,corrshock,marketshock,252)
            st.session_state['stress175_result']=(result,dict(symbol=symbol,years=years,confidence=confidence,split=split,capital=capital,volshock=volshock,corrshock=corrshock,marketshock=marketshock))
        except Exception as e: st.error(str(e)); return
    if 'stress175_result' not in st.session_state: return
    (net,regime,metrics,regimes,scenarios,shocks,threshold),cfg=st.session_state['stress175_result']; st.write('Last completed configuration',cfg)
    m=metrics.iloc[-1]; a,b,c=st.columns(3); a.metric('Portfolio daily VaR',f"${m['Daily VaR']*cfg['capital']:,.0f}"); b.metric('Portfolio daily ES',f"${m['Daily ES']*cfg['capital']:,.0f}"); c.metric('Holdout drawdown',f"{m['Max drawdown']:.2%}")
    st.dataframe(metrics,hide_index=True); st.caption('Losses expressed as positive fractions; negative VaR is possible. ES averages the worst ceil(tail probability × sample size) observations. Small tails are noisy.')
    def plot(fig,title):
        fig.update_layout(template='plotly_dark',title=title,paper_bgcolor='#101c2a',height=400); st.plotly_chart(fig,use_container_width=True)
    eq=(1+net).cumprod(); fig=go.Figure()
    for col in eq: fig.add_scatter(x=eq.index,y=eq[col]*cfg['capital'],name=col)
    plot(fig,'Holdout equity'); plot(go.Figure(go.Histogram(x=-net.Portfolio*100)),'Portfolio daily loss distribution (%)')
    st.subheader('Market regimes'); st.caption(f'Prior-session 20-day annualized volatility above training median ({threshold:.2%}) takes precedence; otherwise prior close versus 40-day moving average. Regime means are conditional, not contiguous investment returns.')
    st.dataframe(regimes,hide_index=True); fig=go.Figure()
    for name,g in regimes.groupby('Strategy'): fig.add_bar(x=g.Regime,y=g['Mean daily return']*100,name=name)
    plot(fig,'Conditional mean daily returns (%)')
    st.subheader('Historical crisis windows (holdout overlap only)'); dates=pd.DatetimeIndex(net.index).tz_localize(None); crisis=[]
    for name,start,end in [('COVID selloff','2020-02-19','2020-03-23'),('2022 tightening','2022-01-03','2022-12-30'),('2023 banking stress','2023-03-08','2023-03-31'),('April 2025 selloff','2025-04-02','2025-04-09')]:
        g=net.loc[(dates>=start)&(dates<=end)]
        crisis.append({'Window':name,'Sessions':len(g),'Portfolio return':(1+g.Portfolio).prod()-1 if len(g) else np.nan,'Coverage':'No overlap' if not len(g) else 'Full date span' if dates.min()<=pd.Timestamp(start) and dates.max()>=pd.Timestamp(end) else 'Partial'})
    st.dataframe(pd.DataFrame(crisis),hide_index=True)
    st.subheader('Hypothetical shocks'); st.dataframe(scenarios,hide_index=True); plot(go.Figure(go.Bar(x=scenarios.Scenario,y=scenarios['Daily volatility']*100)),'Training covariance stress: daily volatility (%)'); st.dataframe(shocks.assign(Dollar_PnL=shocks['Hypothetical return']*cfg['capital']))
    st.caption('Equal-weight daily sleeve portfolio; underlying strategy costs included, additional sleeve rebalancing costs excluded. Correlation stress blends training covariance toward perfect positive correlation. Market shock uses last modeled exposure, not a forecast. Adjusted historical prices, no intraday execution. Historical windows may not overlap holdout. No live orders.')
    st.download_button('Export holdout returns and regimes',net.assign(Regime=regime).to_csv(),'stress175_returns.csv'); st.download_button('Export risk metrics',metrics.to_csv(index=False),'stress175_risk.csv'); st.download_button('Export scenarios',scenarios.to_csv(index=False),'stress175_scenarios.csv')


def risk186_report(a, marks=None, policy=None, now=None):
    """Snapshot-based account risk; UTC daily reference is last recorded prior-day equity."""
    policy=policy or {}; now=now or datetime.now(timezone.utc)
    marks=a['marks'] if marks is None else marks
    values={k:p['qty']*marks.get(k,0.) for k,p in a['positions'].items()}
    equity=a['cash']+sum(values.values()); peak=max(a['peak'],equity)
    prior=[h['equity'] for h in a['history'] if datetime.fromisoformat(h['time']).astimezone(timezone.utc).date()<now.date()]
    baseline=prior[-1] if prior else a['initial']
    daily=equity/baseline-1 if baseline>0 else -1.
    dd=equity/peak-1 if peak>0 else -1.
    weights={k:v/equity if equity>0 else 0. for k,v in values.items()}
    gross=sum(weights.values()); concentration=max(weights.values(),default=0.)
    moves={k:abs(marks[k]/v-1) for k,v in a['marks'].items() if v>0 and k in marks}
    jump=max(moves.values(),default=0.)
    alerts=[]; stops=[]
    if daily<=-policy.get('daily',.05): stops.append('UTC daily loss limit')
    if dd<=-policy.get('drawdown',.10): stops.append('Peak drawdown limit')
    if jump>=policy.get('jump',.10): stops.append('Snapshot price jump circuit breaker')
    if gross>policy.get('gross',.8)+1e-8: alerts.append('Gross exposure above limit')
    if concentration>policy.get('concentration',.5)+1e-8: alerts.append('Asset concentration above limit')
    return dict(equity=equity,daily_return=daily,drawdown=dd,gross=gross,concentration=concentration,jump=jump,weights=weights,alerts=alerts,stops=stops,baseline=baseline)


def risk186_ui():
    st.header('Institutional risk control center'); st.caption('V18.6 | Separate virtual accounts | Last recorded marks, not continuous monitoring')
    p=st.session_state.get('risk186_policy',dict(gross=.8,concentration=.5,daily=.05,drawdown=.10,jump=.10))
    with st.form('risk186_settings'):
        q={k:st.slider(label,.01,hi,float(p[k]),.01) for k,label,hi in [('gross','Gross exposure cap',1.),('concentration','Single asset cap',1.),('daily','UTC daily loss stop',.5),('drawdown','Peak drawdown stop',.5),('jump','Snapshot price jump stop',.5)]}
        if st.form_submit_button('Apply risk policy'):
            st.session_state['risk186_policy']=q; p=q
    for key,label in [('algo18_account','Algorithmic account'),('oms183_account','OMS account')]:
        st.subheader(label); a=st.session_state.get(key)
        if a is None: st.info('Create an account in its trading workspace.'); continue
        r=risk186_report(a,policy=p); c=st.columns(4)
        c[0].metric('Equity',f"${r['equity']:,.2f}"); c[1].metric('UTC daily return',f"{r['daily_return']:.2%}"); c[2].metric('Drawdown',f"{r['drawdown']:.2%}"); c[3].metric('Gross exposure',f"{r['gross']:.2%}")
        st.bar_chart(pd.Series(r['weights'],name='Equity weight')); st.write('Last recorded risk events:',a.get('risk186_events',[]))
        for msg in r['alerts']+r['stops']: st.warning(msg)
        if a['halted']: st.error('Risk stop latched; advance fresh snapshots in trading workspace to attempt liquidation.')
        if st.button('Latch emergency stop',key='risk186_stop_'+key):
            a['halted']=True; st.session_state['algo184_running']=False
            for o in a.get('orders',[]):
                if o['status'] in ('Pending','Partially filled'): o['status']='Cancelled'; o['reason']='Central risk stop'
            st.rerun()
        st.download_button('Export risk report',json.dumps(r,indent=2),key+'_risk.json',key='risk186_export_'+key)
    st.caption('Policy applies on subsequent execution cycles. Daily reference uses last recorded prior UTC day equity, or initial capital. Price jump is between snapshots, not annualized volatility. Policies are session-only; liquidation depends on available depth.')


def algo18_step(account, books, signals, cap=.8, fee=10., slip=5., loss=.1, emergency=False, allocation=None, policy=None):
    """Atomic simulated rebalance against supplied snapshots; no network orders."""
    import copy
    a=copy.deepcopy(account)
    if not (0<=cap<=1 and 0<=fee<=100 and 0<=slip<=100 and 0<loss<1): raise ValueError('Invalid risk settings')
    if set(books)!=set(a['positions']) or set(signals)!=set(books): raise ValueError('Asset mismatch')
    mids={}; seq={}
    for s,(bids,asks,stamp,sequence) in books.items():
        validate(bids,asks); mids[s]=(bids[0][0]+asks[0][0])/2; seq[s]=str(sequence)
        if not np.isfinite(mids[s]) or mids[s]<=0 or not 0<=signals[s]<=1: raise ValueError('Invalid snapshot or signal')
        age=(datetime.now(timezone.utc)-datetime.fromisoformat(stamp)).total_seconds()
        if not -5<=age<=30: raise ValueError('Snapshot stale; refresh before trading')
        if seq[s]=='Unknown' or seq[s]==a['sequences'].get(s): raise ValueError('Duplicate or unknown snapshot; refresh all assets')
    def equity(): return a['cash']+sum(a['positions'][s]['qty']*mids[s] for s in mids)
    concentration=1.
    if policy is not None:
        cap=min(cap,policy['gross']); loss=min(loss,policy['drawdown']); concentration=policy['concentration']
        report=risk186_report(a,mids,policy); a['risk186_events']=report['alerts']+report['stops']; emergency=emergency or bool(report['stops'])
    before=equity(); a['peak']=max(a['peak'],before)
    a['halted']=a['halted'] or emergency or before<=a['peak']*(1-loss)
    allocation=allocation if allocation is not None else {s:1/len(mids) for s in mids}
    if set(allocation)!=set(mids) or any(not np.isfinite(v) or v<0 for v in allocation.values()) or abs(sum(allocation.values())-1)>1e-6: raise ValueError('Invalid allocation weights')
    targets={s:0. if a['halted'] else before*min(concentration,cap*signals[s]*allocation[s])/mids[s] for s in mids}
    rate=fee/10000; impact=slip/10000
    for side in ('Sell','Buy'):
        for s in mids:
            p=a['positions'][s]; delta=targets[s]-p['qty']; qty=max(0.,delta if side=='Buy' else -delta)
            if qty<1e-10: continue
            rows=books[s][1 if side=='Buy' else 0]; filled=0.; value=0.
            for price,size in rows:
                px=price*(1+impact if side=='Buy' else 1-impact)
                take=min(qty-filled,size)
                if side=='Buy':
                    room=max(0.,cap*(equity()+filled*mids[s]-value*(1+rate))-sum(a['positions'][k]['qty']*mids[k] for k in mids)-filled*mids[s])
                    take=min(take,max(0.,a['cash']-value*(1+rate))/(px*(1+rate)),room/(mids[s]+cap*(px*(1+rate)-mids[s])))
                    assetroom=max(0.,concentration*(equity()+filled*mids[s]-value*(1+rate))-(p['qty']+filled)*mids[s])
                    take=min(take,assetroom/(mids[s]+concentration*(px*(1+rate)-mids[s])))
                if take<=0: break
                filled+=take; value+=take*px
                if filled>=qty-1e-10: break
            if filled<=0: continue
            cost=value*rate; realized=0.
            if side=='Buy':
                p['basis']+=value+cost; p['qty']+=filled; a['cash']-=value+cost
            else:
                basis=p['basis']*filled/p['qty']; realized=value-cost-basis; p['basis']-=basis; p['qty']-=filled; a['cash']+=value-cost; a['realized']+=realized
            a['fees']+=cost; a['journal'].append(dict(time=books[s][2],asset=s,side=side,requested=qty,filled=filled,price=value/filled,fee=cost,realized=realized))
    after=equity(); a['peak']=max(a['peak'],after); a['halted']=a['halted'] or after<=a['peak']*(1-loss)
    a['sequences']=seq; a['marks']=mids; a['history'].append(dict(time=datetime.now(timezone.utc).isoformat(),equity=after,drawdown=after/a['peak']-1,cash=a['cash']))
    return a


def algo181_predict(data, mode):
    """Fit on known open-to-open outcomes; predict latest completed candle."""
    from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    d=data.sort_index().copy(); d=d.loc[~d.index.duplicated(keep='last')]
    c=d.Close.astype(float); o=d.Open.astype(float); r=c.pct_change()
    X=pd.DataFrame({'Return 1':r,'Momentum 5':c.pct_change(5),'Momentum 20':c.pct_change(20),'Volatility 10':r.rolling(10).std(),'Volatility 20':r.rolling(20).std(),'MA deviation':c/c.rolling(20).mean()-1,'Daily range':(d.High-d.Low)/c,'Open gap':o/c.shift(1)-1,'Volume ratio':d.Volume/d.Volume.rolling(20).mean()-1}).replace([np.inf,-np.inf],np.nan)
    future=o.shift(-2)/o.shift(-1)-1
    train=X.assign(outcome=future).iloc[:-2].dropna()
    if len(train)<80 or X.iloc[-1].isna().any(): raise ValueError('Insufficient valid ML features or training history')
    y=(train.outcome>0).astype(int)
    if y.nunique()!=2: raise ValueError('Both training outcome classes required')
    models={'Logistic regression':make_pipeline(StandardScaler(),LogisticRegression(max_iter=1000)), 'Random Forest':RandomForestClassifier(n_estimators=150,max_depth=5,min_samples_leaf=10,random_state=42,n_jobs=1), 'Gradient Boosting':GradientBoostingClassifier(n_estimators=80,max_depth=2,min_samples_leaf=10,random_state=42)}
    model=models[mode]; model.fit(train[X.columns],y)
    prob=float(model.predict_proba(X.iloc[[-1]])[0,1])
    return dict(probability=prob,training_rows=len(train),feature_date=str(X.index[-1]),last_training_feature=str(train.index[-1]))


def algo182_allocate(histories, signals, method, shrink=.15):
    """Long-only sleeve weights; inactive signals retain their allocation in cash."""
    from scipy.optimize import minimize
    names=list(signals); n=len(names)
    if not n or any(not np.isfinite(v) or not 0<=v<=1 for v in signals.values()): raise ValueError('Invalid signals')
    equal=np.ones(n)/n
    if method=='Equal weight': w=equal
    elif method=='Signal weighted':
        v=np.array(list(signals.values())); w=v/v.sum() if v.sum()>0 else equal
    else:
        x=pd.concat({k:histories[k].pct_change(fill_method=None) for k in names},axis=1).dropna().tail(120)
        if len(x)<60 or not np.isfinite(x.to_numpy()).all(): raise ValueError('Need 60 aligned daily returns for allocation')
        mu=x.mean().to_numpy()*252; raw=x.cov().to_numpy()*252
        cov=(1-shrink)*raw+shrink*np.diag(np.diag(raw))+np.eye(n)*1e-9
        def var(w): return float(w@cov@w)
        def parity(w): return float(np.sum((w*(cov@w)/var(w)-1/n)**2))
        objectives={'Minimum variance':var,'Maximum Sharpe':lambda w: -float(w@mu)/np.sqrt(var(w)),'Risk parity':parity}
        if n==1: w=equal
        else:
            res=minimize(objectives[method],equal,method='SLSQP',bounds=[(0,1)]*n,constraints=[{'type':'eq','fun':lambda w:w.sum()-1}],options={'ftol':1e-12,'maxiter':500})
            if not res.success or not np.isfinite(res.x).all() or abs(res.x.sum()-1)>1e-6 or min(res.x)<-1e-7: raise ValueError('Allocation optimization failed: '+res.message)
            w=np.maximum(res.x,0); w/=w.sum()
    return dict(zip(names,map(float,w)))


def algo184_cycle(a, mode, threshold, cap, fee, slip, method, loss, emergency, policy=None, unified=False):
    ml_modes={'Logistic regression','Random Forest','Gradient Boosting'}
    import yfinance as yf
    signals={}; diagnostics=[]; histories={}
    for s in a['positions']:
        if emergency or a['halted']:
            signals[s]=0.; continue
        raw=yf.Ticker(PRODUCTS[s]).history(period='2y' if mode in ml_modes else '1y',interval='1d',auto_adjust=True).iloc[:-1]
        d=raw.Close.dropna(); histories[s]=d.rename_axis('Date').set_axis(d.index.tz_localize(None).normalize())
        if len(d)<60 or not np.isfinite(d).all() or (d<=0).any(): raise ValueError('Insufficient valid daily history')
        t=float(d.rolling(10).mean().iloc[-1]>d.rolling(40).mean().iloc[-1]); m=float(d.pct_change(10).iloc[-1]>0); z=(d.iloc[-1]-d.rolling(40).mean().iloc[-1])/max(d.rolling(40).std().iloc[-1],1e-12); r=float(z<-.5)
        v=d.pct_change().rolling(40).std().iloc[-1]*np.sqrt(252); scale=min(1.,.2/max(v,1e-12))
        if mode in ml_modes:
            info=algo181_predict(raw,mode); signals[s]=float(info['probability']>=threshold)*scale
            diagnostics.append(dict(asset=s,model=mode,threshold=threshold,signal=signals[s],**info)); continue
        signals[s]={'Trend':t*scale,'Momentum':m*scale,'Mean reversion':r*scale,'Ensemble':(t+m+r)/3*scale,'Benchmark':1.}[mode]
    allocation=algo182_allocate(histories,signals,'Equal weight' if emergency or a['halted'] else method)
    books={s:fetch_book(s) for s in a['positions']}; a=(unified19_step(a,books,signals,allocation,cap,fee,slip,loss,emergency,policy) if unified else algo18_step(a,books,signals,cap,fee,slip,loss,emergency,allocation,policy)); a['allocation_diagnostics']=[dict(asset=s,sleeve_weight=allocation[s],signal=signals[s],target_exposure=0. if a['halted'] else cap*allocation[s]*signals[s]) for s in signals]; a['allocation_method']=method; a['ml_diagnostics']=diagnostics
    return a


def account185_restore(raw, kind):
    """Validate a portable paper account by replaying its execution ledger."""
    if len(raw)>20_000_000: raise ValueError('Backup exceeds 20 MB')
    def unique(pairs):
        d={}
        for k,v in pairs:
            if k in d: raise ValueError('Duplicate JSON key')
            d[k]=v
        return d
    a=json.loads(raw,object_pairs_hook=unique)
    if not isinstance(a,dict): raise ValueError('Expected account object')
    if 'schema' in a:
        if a['schema']!=1 or a.get('kind')!=kind: raise ValueError('Backup type or schema mismatch')
        a=a['account']
    if kind not in ('algo','oms') or ('orders' in a)!=(kind=='oms'): raise ValueError('Wrong account type')
    def num(x, nonnegative=False):
        if type(x) not in (int,float) or not math.isfinite(x) or abs(x)>1e15 or (nonnegative and x< -1e-8): raise ValueError('Invalid numeric value')
        return float(x)
    def same(x,y):
        if not math.isclose(num(x),num(y),rel_tol=1e-8,abs_tol=1e-7): raise ValueError('Ledger reconciliation failed')
    def stamp(x):
        if not isinstance(x,str) or datetime.fromisoformat(x).tzinfo is None: raise ValueError('Invalid timestamp')
    initial=num(a['initial'],True); cash=initial; fees=realized=0.
    if not 100<=initial<=1e8 or type(a['halted']) is not bool: raise ValueError('Invalid account header')
    positions=a['positions']; assets=set(positions)
    if not assets or not assets<=set(PRODUCTS) or (kind=='oms' and assets!=set(PRODUCTS)): raise ValueError('Invalid assets')
    replay={s:[0.,0.] for s in assets}; totals={}
    for j in a['journal']:
        s=j['asset']; side=j['side']; stamp(j['time']); q=num(j['quantity' if kind=='oms' else 'filled'],True); p=num(j['price'],True); f=num(j['fee'],True)
        if q<=0 or p<=0 or f<0 or side not in ('Buy','Sell'): raise ValueError('Invalid execution')
        if kind=='algo' and num(j['requested'],True)+1e-8<q: raise ValueError('Overfill')
        r=replay[s]; v=q*p; pnl=0.
        if side=='Buy': cash-=v+f; r[0]+=q; r[1]+=v+f
        else:
            if q>r[0]+1e-8 or r[0]<=0: raise ValueError('Unsupported short position')
            removed=r[1]*q/r[0]; r[0]-=q; r[1]-=removed; cash+=v-f; pnl=v-f-removed
        if cash< -1e-7: raise ValueError('Negative cash in ledger')
        same(j['realized'],pnl); realized+=pnl; fees+=f
        if kind=='oms':
            k=j['order_id']; t=totals.setdefault(k,[s,side,0.,0.,0.]);
            if t[:2]!=[s,side]: raise ValueError('Order fill mismatch')
            t[2]+=q; t[3]+=v; t[4]+=f
    same(a['cash'],cash); same(a['fees'],fees); same(a['realized'],realized)
    for s,p in positions.items():
        same(num(p['qty'],True),replay[s][0]); same(num(p['basis'],True),replay[s][1])
    marks=a['marks']; sequences=a['sequences']
    if not set(marks)<=assets or set(sequences)!=set(marks): raise ValueError('Invalid marks or sequences')
    for s,p in marks.items():
        if num(p,True)<=0 or not isinstance(sequences[s],str) or sequences[s]=='Unknown': raise ValueError('Invalid market mark')
    if any(p['qty']>1e-8 and s not in marks for s,p in positions.items()): raise ValueError('Missing position mark')
    peak=num(a['peak'],True); equity=cash+sum(p['qty']*marks.get(s,0) for s,p in positions.items())
    if peak+1e-7<max(initial,equity): raise ValueError('Invalid equity peak')
    for h in a['history']:
        stamp(h['time']); e=num(h['equity'],True); num(h['cash'],True)
        if e>peak+1e-7: raise ValueError('Invalid history peak')
        if kind=='algo' and not -1.0000001<=num(h['drawdown'])<=1e-8: raise ValueError('Invalid drawdown')
    if a['history']: same(a['history'][-1]['equity'],equity); same(a['history'][-1]['cash'],cash)
    if kind=='oms':
        for i,o in enumerate(a['orders'],1):
            if type(o['id']) is not int or o['id']!=i or o['asset'] not in assets or o['side'] not in ('Buy','Sell') or o['type'] not in ('Market','Limit'): raise ValueError('Invalid order')
            stamp(o['submitted']); q=num(o['quantity'],True); f=num(o['filled'],True)
            if q<=0 or f>q+1e-8 or o['status'] not in ('Pending','Partially filled','Filled','Cancelled','Expired'): raise ValueError('Invalid order state')
            if o['type']=='Limit' and num(o['limit'],True)<=0: raise ValueError('Invalid limit')
            t=totals.pop(i,[o['asset'],o['side'],0.,0.,0.]);
            if t[:2]!=[o['asset'],o['side']]: raise ValueError('Order mismatch')
            for x,y in zip([f,o['notional'],o['fees']],t[2:]): same(x,y)
            if o['status']=='Filled': same(f,q)
            if o['status'] in ('Pending','Partially filled'):
                o['status']='Cancelled'; o['reason']='Cancelled on backup recovery'
        if totals: raise ValueError('Orphan execution')
    # Diagnostics are not trusted or needed to recover accounting.
    keys=['initial','cash','positions','peak','halted','sequences','marks','history','journal','fees','realized']+(['orders'] if kind=='oms' else [])
    return {k:a[k] for k in keys}


def account185_ui(key,kind):
    with st.expander('Account backup and recovery',expanded=key not in st.session_state):
        st.caption('Save a JSON backup to your device. Restore only trusted backups. Recovery pauses automation and cancels outstanding OMS orders. Settings and timer counters are not restored.')
        if key in st.session_state:
            a=st.session_state[key]
            st.download_button('Download recovery backup',json.dumps(dict(schema=1,kind=kind,account=a),allow_nan=False,indent=2),f'{kind}_v185_backup.json',key=key+'_backup')
        raw=st.file_uploader('Restore JSON backup',type=['json'],key=key+'_upload')
        confirm=st.checkbox('Confirm replace current account (if any)',key=key+'_restore_confirm')
        if st.button('Validate and restore',disabled=raw is None or not confirm,key=key+'_restore'):
            try:
                restored=account185_restore(raw.getvalue(),kind)
            except (ValueError,TypeError,KeyError,OverflowError,AttributeError) as e:
                st.error('Backup rejected: '+str(e)); return
            st.session_state['algo184_running']=False
            if kind=='algo':
                st.session_state.pop('algo184_monitor',None)
                st.session_state['algo18_stop']=False
            st.session_state[key]=restored
            st.rerun()


def algo18_ui():
    st.header('Integrated algorithmic paper trading'); st.caption('V18.6 | Timed active-session execution | Virtual funds only')
    key='algo18_account'; assets=list(PRODUCTS)
    account185_ui(key,'algo')
    if key not in st.session_state:
        capital=st.number_input('Starting virtual capital ($)',100.,1e8,25000.,key='algo18_capital')
        selected=st.multiselect('Assets',assets,default=assets,key='algo18_assets')
        if st.button('Create virtual account',disabled=not selected):
            st.session_state[key]=dict(initial=capital,cash=capital,positions={s:dict(qty=0.,basis=0.) for s in selected},peak=capital,halted=False,sequences={},marks={},history=[],journal=[],fees=0.,realized=0.); st.rerun()
        return
    a=st.session_state[key]
    mode=st.selectbox('Strategy',['Trend','Momentum','Mean reversion','Ensemble','Benchmark','Logistic regression','Random Forest','Gradient Boosting'],key='algo18_mode')
    ml_modes={'Logistic regression','Random Forest','Gradient Boosting'}
    threshold=st.slider('ML entry probability',.50,.90,.55,.01,key='algo181_threshold') if mode in ml_modes else .55
    c1,c2,c3=st.columns(3); cap=c1.slider('Gross exposure cap',.05,1.,.8,key='algo18_cap'); fee=c2.slider('Fee (bps)',0.,100.,10.,key='algo18_fee'); slip=c3.slider('Extra slippage (bps)',0.,100.,5.,key='algo18_slip')
    method=st.selectbox('Portfolio allocation',['Equal weight','Minimum variance','Maximum Sharpe','Risk parity','Signal weighted'],key='algo182_method')
    loss=st.slider('Peak equity loss stop',.01,.5,.1,key='algo18_loss'); emergency=st.checkbox('Emergency liquidation / latch stop',key='algo18_stop')
    interval=st.selectbox('Automatic cycle interval (seconds)',[30,60,120,300,600],index=2,key='algo184_interval')
    runkey='algo184_running'; metakey='algo184_monitor'
    monitor=st.session_state.setdefault(metakey,dict(attempts=0,completed=0,errors=0,last_attempt=None,last_error=''))
    if emergency or a['halted']: st.session_state[runkey]=False
    b1,b2,b3=st.columns(3)
    if b1.button('Start automatic cycles',disabled=emergency or a['halted'] or not hasattr(st,'fragment'),key='algo184_start'):
        st.session_state[runkey]=True
    if b2.button('Pause automatic cycles',key='algo184_pause'): st.session_state[runkey]=False
    manual=b3.button('Advance one cycle',key='algo18_advance',disabled=st.session_state.get(runkey,False))
    if st.checkbox('Confirm discard virtual account',key='algo18_confirm') and st.button('Discard account',key='algo18_reset'):
        st.session_state[runkey]=False; st.session_state.pop(metakey,None); del st.session_state[key]; st.rerun()
    def render():
        import time
        a=st.session_state[key]; monitor=st.session_state[metakey]
        running=st.session_state.get(runkey,False)
        now=time.time(); last=monitor['last_attempt']
        due=running and (last is None or now-last>=interval)
        # Manual clicks are consumed once even if a fragment reruns.
        if manual and not st.session_state.get('algo184_manual_consumed',False) or due:
            st.session_state['algo184_manual_consumed']=True
            monitor['attempts']+=1; monitor['last_attempt']=now
            try:
                a=algo184_cycle(a,mode,threshold,cap,fee,slip,method,loss,emergency,st.session_state.get('risk186_policy',dict(gross=.8,concentration=.5,daily=.05,drawdown=.10,jump=.10)))
                st.session_state[key]=a; monitor['completed']+=1; monitor['last_error']=''
                if a['halted']: st.session_state[runkey]=False
            except Exception as e:
                monitor['errors']+=1; monitor['last_error']=str(e); st.session_state[runkey]=False
        st.write('Automatic cycles: '+('Running' if st.session_state.get(runkey,False) else 'Paused'))
        c=st.columns(3); c[0].metric('Attempts',monitor['attempts']); c[1].metric('Completed',monitor['completed']); c[2].metric('Errors',monitor['errors'])
        if monitor['last_attempt'] is not None: st.caption('Last attempt UTC: '+datetime.fromtimestamp(monitor['last_attempt'],timezone.utc).isoformat())
        if monitor['last_error']: st.error(monitor['last_error']+' | Automatic cycles paused.')
        if a.get('allocation_diagnostics'):
            st.subheader('Last cycle allocation: '+a['allocation_method']); alloc=pd.DataFrame(a['allocation_diagnostics']); st.dataframe(alloc,hide_index=True); st.bar_chart(alloc.set_index('asset')[['sleeve_weight','target_exposure']]); st.download_button('Export allocation',alloc.to_csv(index=False),'algo182_allocation.csv')
        if a.get('ml_diagnostics'):
            st.subheader('Last executed cycle: ML signals'); st.dataframe(pd.DataFrame(a['ml_diagnostics']),hide_index=True)
            st.caption('Uncalibrated model probabilities; fitted on completed historical labels. Snapshot execution differs from the research open-to-open target.')
        eq=a['cash']+sum(p['qty']*a['marks'].get(s,0) for s,p in a['positions'].items()); unreal=sum(p['qty']*a['marks'].get(s,0)-p['basis'] for s,p in a['positions'].items())
        c=st.columns(4); c[0].metric('Equity (last mark)',f'${eq:,.2f}'); c[1].metric('Cash',f"${a['cash']:,.2f}"); c[2].metric('Realized P&L',f"${a['realized']:,.2f}"); c[3].metric('Unrealized P&L',f'${unreal:,.2f}')
        if a['halted']: st.warning('Risk stop latched. Further cycles target liquidation only; fills depend on displayed depth.')
        st.dataframe(pd.DataFrame([dict(asset=s,quantity=p['qty'],basis=p['basis'],mark=a['marks'].get(s)) for s,p in a['positions'].items()]),hide_index=True)
        if a['history']: st.line_chart(pd.DataFrame(a['history']).set_index('time')[['equity']]); st.dataframe(pd.DataFrame(a['journal']),hide_index=True)
        st.download_button('Export virtual trade journal',pd.DataFrame(a['journal']).to_csv(index=False),'algo18_trades.csv'); st.download_button('Export account snapshot',json.dumps(a,indent=2),'algo18_account.json')
        st.caption('Session account; download recovery backups to preserve balances between sessions. Each cycle uses completed daily signals and fresh Simulated tapes. Allocation uses up to 120 aligned daily asset returns, 15% covariance shrinkage and zero risk-free rate. Inactive sleeves remain in cash; signal-weighted mode also scales by signal strength. Risk parity is approximate. Actual exposure can exceed target after market moves or incomplete sales. Models refit each cycle; probabilities are not calibrated. Depth fills are hypothetical; active-session timers only; no independent background execution. A stop cannot guarantee liquidation or cap losses. Existing paper trading account is separate.')
    st.session_state['algo184_manual_consumed']=False
    if hasattr(st,'fragment'):
        st.fragment(run_every=interval if st.session_state.get(runkey,False) else None)(render)()
    else:
        st.caption('Automatic cycles require Streamlit fragment support. Manual execution remains available.')
        render()
    st.caption('Pause stops new cycles, not an in-flight request. Emergency checkbox pauses automation; use Advance one cycle to attempt liquidation. Risk stops and errors pause automation. Keep this workspace and browser session active.')


def oms183_step(account, books, cap=.8, fee=10., slip=5., loss=.1, emergency=False, policy=None):
    """Atomic snapshot matching, shared displayed depth, FIFO submission order."""
    import copy
    a=copy.deepcopy(account)
    if not (0<=cap<=1 and 0<=fee<=100 and 0<=slip<=100 and 0<loss<1): raise ValueError('Invalid risk settings')
    if set(books)!=set(a['positions']): raise ValueError('Asset mismatch')
    mids={}; depth={}; seq={}
    for s,(bids,asks,stamp,sequence) in books.items():
        validate(bids,asks)
        if any(not math.isfinite(p) or not math.isfinite(q) or p<=0 or q<=0 for p,q in bids+asks): raise ValueError('Invalid depth')
        if not -5<=(datetime.now(timezone.utc)-datetime.fromisoformat(stamp)).total_seconds()<=30: raise ValueError('Stale snapshot')
        seq[s]=str(sequence)
        if seq[s]=='Unknown' or seq[s]==a['sequences'].get(s): raise ValueError('Duplicate or unknown snapshot')
        mids[s]=(bids[0][0]+asks[0][0])/2
        depth[s]={'Buy':[list(x) for x in asks],'Sell':[list(x) for x in bids]}
    def equity(): return a['cash']+sum(p['qty']*mids[s] for s,p in a['positions'].items())
    def gross(): return sum(p['qty']*mids[s] for s,p in a['positions'].items())
    concentration=1.
    if policy is not None:
        cap=min(cap,policy['gross']); loss=min(loss,policy['drawdown']); concentration=policy['concentration']
        report=risk186_report(a,mids,policy); a['risk186_events']=report['alerts']+report['stops']; emergency=emergency or bool(report['stops'])
    a['peak']=max(a['peak'],equity()); a['halted']=a['halted'] or emergency or equity()<=a['peak']*(1-loss)
    active={'Pending','Partially filled'}
    if a['halted']:
        for o in a['orders']:
            if o['status'] in active: o['status']='Cancelled'; o['reason']='Risk stop'
        for s,p in a['positions'].items():
            if p['qty']>1e-10: oms183_submit(a,s,'Sell','Market',p['qty'],None,liquidation=True)
    rate=fee/10000; impact=slip/10000
    for o in a['orders']:
        if o['status'] not in active: continue
        s=o['asset']; side=o['side']; p=a['positions'][s]; buy=side=='Buy'
        for row in depth[s][side]:
            if row[1]<=0: continue
            px=row[0]*(1+impact if buy else 1-impact)
            if o['type']=='Limit' and (px>o['limit'] if buy else px<o['limit']): break
            q=min(o['quantity']-o['filled'],row[1])
            if buy:
                if a['halted']: break
                q=min(q,max(0,a['cash'])/(px*(1+rate)),max(0,cap*equity()-gross())/(mids[s]+cap*(px*(1+rate)-mids[s])))
                q=min(q,max(0,concentration*equity()-p['qty']*mids[s])/(mids[s]+concentration*(px*(1+rate)-mids[s])))
            else: q=min(q,p['qty'])
            if q<=1e-12: break
            value=q*px; cost=value*rate; realized=0.
            if buy: a['cash']-=value+cost; p['qty']+=q; p['basis']+=value+cost
            else:
                removed=p['basis']*q/p['qty']; p['qty']-=q; p['basis']-=removed; a['cash']+=value-cost; realized=value-cost-removed; a['realized']+=realized
            row[1]-=q; o['filled']+=q; o['notional']+=value; o['fees']+=cost; a['fees']+=cost
            a['journal'].append(dict(order_id=o['id'],time=books[s][2],asset=s,side=side,quantity=q,price=px,fee=cost,realized=realized))
            if o['quantity']-o['filled']<=1e-10: break
        if o['quantity']-o['filled']<=1e-10: o['status']='Filled'
        elif o['type']=='Market': o['status']='Expired'; o['reason']='Unfilled IOC remainder'
        else: o['status']='Partially filled' if o['filled']>0 else 'Pending'
        if equity()<=a['peak']*(1-loss): a['halted']=True
    if a['halted']:
        for o in a['orders']:
            if o['status'] in active: o['status']='Cancelled'; o['reason']='Risk stop'
    a['marks']=mids; a['sequences']=seq; a['peak']=max(a['peak'],equity()); a['history'].append(dict(time=datetime.now(timezone.utc).isoformat(),equity=equity(),cash=a['cash']))
    return a


def oms183_submit(a,asset,side,kind,qty,limit,liquidation=False):
    if asset not in a['positions'] or side not in ('Buy','Sell') or kind not in ('Market','Limit') or not math.isfinite(qty) or qty<=0: raise ValueError('Invalid order')
    if kind=='Limit' and (limit is None or not math.isfinite(limit) or limit<=0): raise ValueError('Invalid limit')
    if a['halted'] and not liquidation: raise ValueError('Risk stop latched')
    a['orders'].append(dict(id=len(a['orders'])+1,asset=asset,side=side,type=kind,quantity=float(qty),limit=limit,filled=0.,notional=0.,fees=0.,status='Pending',reason='',submitted=datetime.now(timezone.utc).isoformat()))


def oms183_ui():
    st.header('Advanced order management system'); st.caption('V19.0 | Shared OMS ledger | Manual snapshot matching only')
    key='oms183_account'
    account185_ui(key,'oms')
    if key not in st.session_state:
        capital=st.number_input('Starting virtual capital',100.,1e8,25000.,key='oms183_capital')
        if st.button('Create OMS account'):
            st.session_state[key]=dict(initial=capital,cash=capital,positions={s:dict(qty=0.,basis=0.) for s in PRODUCTS},peak=capital,halted=False,sequences={},marks={},history=[],journal=[],orders=[],fees=0.,realized=0.); st.rerun()
        return
    a=st.session_state[key]
    c=st.columns(4); cap=c[0].slider('Exposure cap',.05,1.,.8,key='oms183_cap'); fee=c[1].slider('Fee bps',0.,100.,10.,key='oms183_fee'); slip=c[2].slider('Slippage bps',0.,100.,5.,key='oms183_slip'); loss=c[3].slider('Drawdown stop',.01,.5,.1,key='oms183_loss')
    with st.form('oms183_ticket'):
        asset=st.selectbox('Asset',list(PRODUCTS)); side=st.radio('Side',['Buy','Sell'],horizontal=True); kind=st.radio('Order type',['Market','Limit'],horizontal=True); qty=st.number_input('Quantity (asset units)',min_value=.000001,value=.01,format='%.6f'); limit=st.number_input('Limit price (ignored for market)',min_value=.000001,value=100.,format='%.6f')
        if st.form_submit_button('Submit virtual order',disabled=a['halted']):
            try: oms183_submit(a,asset,side,kind,qty,limit if kind=='Limit' else None); st.success('Order queued for next snapshot')
            except ValueError as e: st.error(str(e))
    pending=[o['id'] for o in a['orders'] if o['status'] in ('Pending','Partially filled')]
    if pending:
        selected=st.selectbox('Cancel order ID',pending,key='oms183_cancel_id')
        if st.button('Cancel selected order'):
            for o in a['orders']:
                if o['id']==selected: o['status']='Cancelled'; o['reason']='User cancellation'
            st.rerun()
    if st.button('Latch emergency stop'):
        a['halted']=True
        for o in a['orders']:
            if o['status'] in ('Pending','Partially filled'): o['status']='Cancelled'; o['reason']='Risk stop'
    if st.button('Advance OMS snapshot'):
        try:
            a=oms183_step(a,{s:fetch_book(s) for s in a['positions']},cap,fee,slip,loss,policy=st.session_state.get('risk186_policy',dict(gross=.8,concentration=.5,daily=.05,drawdown=.10,jump=.10))); st.session_state[key]=a
        except Exception as e: st.error(str(e))
    eq=a['cash']+sum(p['qty']*a['marks'].get(s,0) for s,p in a['positions'].items())
    c=st.columns(4); c[0].metric('Equity',f'${eq:,.2f}'); c[1].metric('Cash',f"${a['cash']:,.2f}"); c[2].metric('Realized P&L',f"${a['realized']:,.2f}"); c[3].metric('Fees',f"${a['fees']:,.2f}")
    if a['halted']: st.warning('Stop latched. Advance fresh snapshots to attempt liquidation; liquidity may be insufficient.')
    st.subheader('Order blotter'); orders=pd.DataFrame([dict(o,remaining=max(0,o['quantity']-o['filled']),average_fill=o['notional']/o['filled'] if o['filled'] else None) for o in a['orders']]); st.dataframe(orders,hide_index=True)
    st.subheader('Execution blotter'); fills=pd.DataFrame(a['journal']); st.dataframe(fills,hide_index=True)
    st.dataframe(pd.DataFrame([dict(asset=s,**p,mark=a['marks'].get(s)) for s,p in a['positions'].items()]),hide_index=True)
    if a['history']: st.line_chart(pd.DataFrame(a['history']).set_index('time')[['equity']])
    st.download_button('Export orders',orders.to_csv(index=False),'oms183_orders.csv'); st.download_button('Export fills',fills.to_csv(index=False),'oms183_fills.csv'); st.download_button('Export account',json.dumps(a,indent=2),'oms183_account.json')
    st.caption('Market orders expire after one matching cycle; limits persist until filled or cancelled. Orders share snapshot depth in submission order. No funds or inventory reserved at submission; execution is clipped by available cash, inventory and exposure. No passive queue modeling, exchange orders, background matching or automatic server persistence. This account is shared with the V19 unified workspace; the legacy automated account remains separate.')
    if st.checkbox('Confirm discard OMS account') and st.button('Discard OMS account'):
        del st.session_state[key]; st.rerun()


def unified19_step(account, books, signals, allocation, cap=.8, fee=10., slip=5., loss=.1, emergency=False, policy=None):
    """Generate IOC strategy orders on the OMS ledger; never mix pending discretionary orders."""
    import copy
    a=copy.deepcopy(account)
    if set(books)!=set(a['positions']) or set(signals)!=set(books) or set(allocation)!=set(books): raise ValueError('Asset mismatch')
    if any(not math.isfinite(v) or not 0<=v<=1 for v in list(signals.values())+list(allocation.values())) or abs(sum(allocation.values())-1)>1e-6: raise ValueError('Invalid allocation or signal')
    if any(o['status'] in ('Pending','Partially filled') for o in a['orders']) and not (emergency or a['halted']): raise ValueError('Cancel or match pending manual orders before strategy rebalance')
    mids={s:(b[0][0][0]+b[1][0][0])/2 for s,b in books.items()}
    equity=a['cash']+sum(p['qty']*mids[s] for s,p in a['positions'].items())
    p=policy or {}; cap=min(cap,p.get('gross',1.)); concentration=p.get('concentration',1.)
    if not (emergency or a['halted']):
        for side in ('Sell','Buy'):
            for s,pos in a['positions'].items():
                delta=max(0.,equity)*min(concentration,cap*signals[s]*allocation[s])/mids[s]-pos['qty']
                q=delta if side=='Buy' else -delta
                if q>1e-10:
                    oms183_submit(a,s,side,'Market',q,None); a['orders'][-1]['source']='Strategy'
    return oms183_step(a,books,cap,fee,slip,loss,emergency,policy)


def unified19_ui():
    st.header('Unified quantitative trading terminal'); st.caption('V19.0 | Shared OMS ledger for strategy and discretionary orders | Simulation only')
    key='oms183_account'; a=st.session_state.get(key)
    if a is not None:
        r=risk186_report(a,policy=st.session_state.get('risk186_policy')); unreal=sum(p['qty']*a['marks'].get(s,0.)-p['basis'] for s,p in a['positions'].items())
        c=st.columns(4); c[0].metric('Equity',f"${r['equity']:,.2f}"); c[1].metric('Gross exposure',f"{r['gross']:.2%}"); c[2].metric('Drawdown',f"{r['drawdown']:.2%}"); c[3].metric('Unrealized P&L',f'${unreal:,.2f}')
        for msg in r['alerts']+r['stops']: st.warning(msg)
        with st.expander('Strategy execution on shared account',expanded=True):
            mode=st.selectbox('Strategy',['Trend','Momentum','Mean reversion','Ensemble','Benchmark','Logistic regression','Random Forest','Gradient Boosting'],key='u19_mode')
            method=st.selectbox('Allocation',['Equal weight','Minimum variance','Maximum Sharpe','Risk parity','Signal weighted'],key='u19_method')
            threshold=st.slider('ML threshold',.5,.9,.55,key='u19_threshold'); cap=st.slider('Strategy exposure cap',.05,1.,.8,key='u19_cap'); fee=st.slider('Strategy fee bps',0.,100.,10.,key='u19_fee'); slip=st.slider('Strategy slippage bps',0.,100.,5.,key='u19_slip')
            if st.button('Run strategy rebalance',disabled=a['halted'],key='u19_run'):
                try:
                    st.session_state[key]=algo184_cycle(a,mode,threshold,cap,fee,slip,method,.1,False,st.session_state.get('risk186_policy',dict(gross=.8,concentration=.5,daily=.05,drawdown=.10,jump=.10)),unified=True); st.rerun()
                except Exception as e: st.error(str(e))
            if a.get('allocation_diagnostics'): st.dataframe(pd.DataFrame(a['allocation_diagnostics']),hide_index=True)
            if a.get('ml_diagnostics'): st.dataframe(pd.DataFrame(a['ml_diagnostics']),hide_index=True)
            st.caption('Strategy cycles are manual and require no outstanding discretionary orders. Existing automated algorithmic account remains separate.')
        rows=[]
        for s,p in a['positions'].items():
            realized=sum(j['realized'] for j in a['journal'] if j['asset']==s); u=p['qty']*a['marks'].get(s,0.)-p['basis']; rows.append(dict(asset=s,realized=realized,unrealized=u,total=realized+u,fees=sum(j['fee'] for j in a['journal'] if j['asset']==s)))
        st.subheader('Asset P&L attribution'); df=pd.DataFrame(rows); st.dataframe(df,hide_index=True); st.bar_chart(df.set_index('asset')[['realized','unrealized']]); st.download_button('Export attribution',df.to_csv(index=False),'v19_attribution.csv')
    else: st.info('Create or restore the shared OMS account below. Existing OMS balances are reused; legacy algorithmic balances are not merged.')
    oms183_ui()


def professional20_attribution(a):
    rows=[]
    for s,p in a['positions'].items():
        j=[x for x in a['journal'] if x['asset']==s]; realized=sum(x['realized'] for x in j); unreal=p['qty']*a['marks'].get(s,0)-p['basis']
        rows.append(dict(asset=s,realized=realized,unrealized=unreal,total=realized+unreal,fees=sum(x['fee'] for x in j),turnover=sum(x['price']*x['quantity'] for x in j)))
    return pd.DataFrame(rows)


def professional20_replay(data, capital=25000., fee=10., exposure=.8, fast=10, slow=40):
    """Separate historical multi-asset portfolio; no live quotes or OMS fills."""
    prices=data.sort_index().dropna(); returns=[]
    for s in prices:
        net,_,_=strategy17_run(prices[s],fast,slow,fee,exposure,.2,.7,252)
        returns.append(net['Ensemble'].rename(s))
    r=pd.concat(returns,axis=1).dropna(); portfolio=r.mean(axis=1); equity=capital*(1+portfolio).cumprod()
    return r,equity


def professional20_ui():
    st.header('Professional command center'); st.caption('V20.0 | Simulated USD cash OMS and separate historical cross-asset research')
    tab, research, audit=st.tabs(['Unified execution','Multi-asset research','Account audit'])
    with tab:
        a=st.session_state.get('oms183_account'); running=st.session_state.get('pro20_running',False)
        interval=st.selectbox('Automatic cycle interval (seconds)',[60,120,300,600],index=1,disabled=running,key='pro20_interval')
        c=st.columns(2)
        if c[0].button('Start shared OMS automation',disabled=running or a is None or bool(a and a['halted']) or not hasattr(st,'fragment')):
            st.session_state['pro20_running']=True; st.session_state['pro20_last']=0.; st.rerun()
        if c[1].button('Pause shared OMS automation'):
            st.session_state['pro20_running']=False; st.rerun()
        if running and hasattr(st,'fragment'):
            @st.fragment(run_every=interval)
            def tick():
                import time
                if not st.session_state.get('pro20_running'): return
                now=time.monotonic()
                if now-st.session_state.get('pro20_last',0)<interval: return
                st.session_state['pro20_last']=now
                try:
                    a=st.session_state['oms183_account']; g=st.session_state
                    if a['halted']: raise ValueError('Risk stop latched')
                    g['oms183_account']=algo184_cycle(a,g.get('u19_mode','Ensemble'),g.get('u19_threshold',.55),g.get('u19_cap',.8),g.get('u19_fee',10.),g.get('u19_slip',5.),g.get('u19_method','Equal weight'),.1,False,g.get('risk186_policy',dict(gross=.8,concentration=.5,daily=.05,drawdown=.1,jump=.1)),unified=True)
                    g['pro20_count']=g.get('pro20_count',0)+1
                    if g['oms183_account']['halted']: g['pro20_running']=False
                except Exception as e:
                    st.session_state['pro20_running']=False; st.session_state['pro20_error']=str(e)
                st.rerun()
            tick()
        st.caption(f"Completed automatic cycles: {st.session_state.get('pro20_count',0)}. Pause before changing orders or restoring accounts.")
        if st.session_state.get('pro20_error'): st.warning(st.session_state['pro20_error'])
        if not running: unified19_ui()
        elif a:
            st.dataframe(professional20_attribution(a),hide_index=True)
            if st.button('Emergency halt automation'):
                st.session_state['pro20_running']=False; a['halted']=True
                for o in a['orders']:
                    if o['status'] in ('Pending','Partially filled'): o['status']='Cancelled'; o['reason']='Risk stop'
                st.rerun()
    with research:
        st.caption('Historical daily equity/ETF simulation, equal-weight strategy sleeves. Not live execution.')
        symbols=st.multiselect('Research universe',['SPY','QQQ','GLD','TLT','AAPL','NVDA','IWM'],default=['SPY','GLD','TLT'])
        fast=st.slider('Fast window',5,30,10); slow=st.slider('Slow window',35,100,40)
        if st.button('Run cross-asset research'):
            try:
                if not symbols: raise ValueError('Select assets')
                d=pd.concat([research16_prices(s).Close.rename(s) for s in symbols],axis=1)
                r,e=professional20_replay(d,fast=fast,slow=slow); st.session_state['pro20_research']=(r,e,dict(symbols=symbols,fast=fast,slow=slow,strategy='Ensemble'))
            except Exception as e: st.error(str(e))
        if 'pro20_research' in st.session_state:
            r,e,cfg=st.session_state['pro20_research']; st.write(cfg); st.line_chart(e); st.dataframe(r.corr()); st.download_button('Export research configuration',json.dumps(cfg),'research20.json'); st.download_button('Export returns',r.to_csv(),'research20.csv')
    with audit:
        a=st.session_state.get('oms183_account')
        if a:
            df=professional20_attribution(a); st.dataframe(df,hide_index=True); st.bar_chart(df.set_index('asset')[['realized','unrealized']]); st.download_button('Export attribution',df.to_csv(index=False),'attribution20.csv')
            if st.button('Validate account ledger'):
                try: account185_restore(json.dumps(a),'oms'); st.success('Ledger reconciled')
                except Exception as e: st.error(str(e))
        else: st.info('Create a shared account first.')


def intelligence201_stats(prices):
    p=prices.copy().sort_index().dropna()
    if len(p)<65 or not np.isfinite(p.to_numpy()).all() or (p<=0).any().any(): raise ValueError('Need 65 aligned positive daily closes')
    r=p.pct_change(fill_method=None).dropna()
    return r, (p.iloc[-1]/p.iloc[-21]-1)*100, r.corr()


def intelligence201_ui():
    st.header('Quantitative intelligence dashboard')
    st.caption('V20.1 | Cross-market research • completed daily price observations • not live quotes')
    universe={'US':'SPY','Germany':'EWG','Japan':'EWJ','UK':'EWU','China':'MCHI','Brazil':'EWZ','India':'INDA','Gold':'GLD','Treasuries':'TLT','Technology':'QQQ'}
    if st.button('Load / refresh market dashboard',key='intel201_load'):
        series={}; errors=[]
        for name,symbol in universe.items():
            try:
                x=research16_prices(symbol).Close.copy(); x.index=pd.to_datetime(x.index).tz_localize(None).normalize(); series[name]=x[~x.index.duplicated()]
            except Exception as e: errors.append(name+': '+str(e))
        st.session_state['intel201_data']=pd.DataFrame(series); st.session_state['intel201_errors']=errors
    if 'intel201_data' not in st.session_state:
        st.info('Load the dashboard to retrieve historical market data.'); return
    for error in st.session_state.get('intel201_errors',[]): st.warning(error)
    try: r,rank,corr=intelligence201_stats(st.session_state['intel201_data'])
    except Exception as e: st.error(str(e)); return
    asset=st.selectbox('Distribution / risk asset',list(r.columns),key='intel201_asset'); x=r[asset]; mu=x.mean(); sd=x.std(ddof=1)
    st.caption(f'Common sample: {r.index[0].date()} – {r.index[-1].date()} | Adjusted USD ETF returns; not local index returns.')
    a,b,c,d=st.columns(4); a.metric('20-session return',f'{rank[asset]:.2f}%'); b.metric('Annualized volatility',f'{sd*np.sqrt(252):.2%}'); c.metric('Daily 95% loss VaR',f'{-x.quantile(.05):.2%}'); d.metric('Observations',len(x))
    def plot(fig,title,height=350):
        fig.update_layout(template='plotly_dark',title=title,paper_bgcolor='#090d15',plot_bgcolor='#090d15',height=height,margin=dict(l=35,r=20,t=45,b=35)); st.plotly_chart(fig,use_container_width=True)
    a,b,c=st.columns(3)
    with a:
        fig=go.Figure(go.Histogram(x=x*100,histnorm='probability density',nbinsx=45,marker_color='#619cf5',name='Observed'))
        if sd>0:
            z=np.linspace(x.min(),x.max(),160); fig.add_trace(go.Scatter(x=z*100,y=np.exp(-.5*((z-mu)/sd)**2)/(sd*np.sqrt(2*np.pi)*100),name='Normal fit',line=dict(color='#d9e7ff')))
        fig.update_xaxes(title='Daily return (%)'); plot(fig,'Return distribution')
    with b:
        h=np.arange(1,61); q=np.linspace(-2.5,2.5,51); z=(mu*h[None,:]+sd*np.sqrt(h[None,:])*q[:,None])*100
        fig=go.Figure(go.Surface(x=h,y=q,z=z,colorscale='Viridis',showscale=False)); fig.update_layout(scene=dict(xaxis_title='Sessions',yaxis_title='Normal z-score',zaxis_title='Return %')); plot(fig,'IID return scenario surface')
    with c:
        w=np.arange(10,61,5); horizons=np.arange(1,21); z=np.array([[x.rolling(int(k)).std().iloc[-1]*np.sqrt(j)*100 for j in horizons] for k in w]); fig=go.Figure(go.Surface(x=horizons,y=w,z=z,colorscale='Plasma',showscale=False)); fig.update_layout(scene=dict(xaxis_title='Horizon',yaxis_title='Lookback',zaxis_title='Volatility %')); plot(fig,'Volatility scaling surface')
    a,b=st.columns(2)
    with a:
        s=rank.sort_values(); plot(go.Figure(go.Bar(x=s.values,y=s.index,orientation='h',marker_color=['#35c995' if v>=0 else '#e65c78' for v in s])),'20-session market ranking (%)')
    with b:
        plot(go.Figure(go.Heatmap(z=corr.values,x=corr.columns,y=corr.index,zmin=-1,zmax=1,colorscale='RdBu',reversescale=True)),'Daily return correlation')
    iso={'US':'USA','Germany':'DEU','Japan':'JPN','UK':'GBR','China':'CHN','Brazil':'BRA','India':'IND'}; names=[n for n in iso if n in rank.index]
    fig=go.Figure(go.Choropleth(locations=[iso[n] for n in names],z=[rank[n] for n in names],text=[universe[n] for n in names],colorscale='RdBu',reversescale=True,zmid=0,colorbar_title='Return %')); fig.update_geos(projection_type='orthographic',showland=True,landcolor='#25283b',showocean=True,oceancolor='#090d15',bgcolor='#090d15'); plot(fig,'Global ETF performance globe',480)
    st.caption('Surfaces are illustrative IID normal / square-root-time scenarios, not forecasts or option-implied surfaces. Globe covers selected country ETF proxies only.')
    st.download_button('Export aligned daily returns',r.to_csv(),'intelligence201_returns.csv')


def main():
    from auth import require_access
    require_access("trading")
    st.markdown("""<style>
    [data-testid="stMainBlockContainer"] {max-width: 1600px; padding-top: 2rem;}
    [data-testid="stMetric"] {background:#101c2a;color:#e5edf5;border:1px solid #30465b;border-radius:6px;padding:12px;}
    [data-testid="stMetric"] label, [data-testid="stMetricValue"] {color:#e5edf5;}
    [data-testid="stMetricValue"] {font-variant-numeric:tabular-nums;font-size:1.4rem;}
    [data-testid="stDataFrame"] {border:1px solid #30465b;border-radius:5px;}
    </style><div style="background:#091624;border:1px solid #30465b;border-left:4px solid #36c99a;padding:20px 24px;margin-bottom:16px;border-radius:6px;color:#e5edf5"><div style="font-size:11px;letter-spacing:3px;color:#75d8bc">AXIOM / QUANTITATIVE INTELLIGENCE</div><div style="font-size:30px;font-weight:650">Quantitative Trading <span style="font-size:14px;color:#75d8bc">V47.0</span></div><div style="font-size:12px;color:#a9bdcf">INSTITUTIONAL RESEARCH DESK · SIMULATION ONLY</div></div>""",unsafe_allow_html=True)
    st.caption('Classic tools · All book depth, prints and order matching are simulated in USD. Daily downloads are separate. Use Market maker for event replay and USD/JPY.')
    groups21={'Overview': ['Quantitative intelligence dashboard', 'Professional command center', 'Unified quantitative trading terminal', 'Institutional trading desk'], 'Risk & execution': ['Institutional risk control center', 'Advanced order management system', 'Integrated algorithmic paper trading', 'Account backup & recovery', 'Order book & liquidity', 'Trading simulation', 'Avellaneda–Stoikov', 'Inventory & risk', 'Execution & costs', 'Paper trading'], 'Strategies & portfolios': ['Quantitative strategy development', 'Quantitative strategy optimization', 'Walk-forward optimization', 'Machine learning strategy construction', 'Multi-strategy portfolio optimization', 'Strategy stress testing and market regimes', 'Historical backtesting', 'Adaptive & machine learning'], 'Quantitative research': ['Advanced quantitative research', 'Advanced market microstructure', 'Calibrated stochastic volatility', 'Advanced futures backtesting', 'Statistical strategy diagnostics'], 'Market intelligence': ['Institutional workstation', 'Order flow intelligence', 'Global market intelligence', 'Derivatives intelligence', 'Command center']}
    division, page = st.session_state.get('v37_route', ('Overview','Quantitative intelligence dashboard'))
    if division not in groups21 or page not in groups21[division]:
        division, page = 'Overview','Quantitative intelligence dashboard'
    if page!='Integrated algorithmic paper trading': st.session_state['algo184_running']=False
    if page!='Professional command center': st.session_state['pro20_running']=False
    if page=='Quantitative intelligence dashboard': intelligence201_ui()
    elif page=='Professional command center': professional20_ui()
    elif page=='Unified quantitative trading terminal': unified19_ui()
    elif page=='Institutional trading desk': desk15_ui()
    elif page=='Institutional risk control center': risk186_ui()
    elif page=='Advanced order management system': oms183_ui()
    elif page=='Integrated algorithmic paper trading': algo18_ui()
    elif page=='Quantitative strategy development': strategy17_ui()
    elif page=='Quantitative strategy optimization': optimization171_ui()
    elif page=='Walk-forward optimization': walkforward172_ui()
    elif page=='Machine learning strategy construction': ml173_ui()
    elif page=='Multi-strategy portfolio optimization': portfolio174_ui()
    elif page=='Strategy stress testing and market regimes': stress175_ui()
    elif page=='Advanced quantitative research': research16_ui()
    elif page=='Advanced market microstructure': micro161_ui()
    elif page=='Calibrated stochastic volatility': calibrated162_ui()
    elif page=='Advanced futures backtesting': futures163_ui()
    elif page=='Statistical strategy diagnostics': diagnostics164_ui()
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
