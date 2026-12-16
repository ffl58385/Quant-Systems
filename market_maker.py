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



def simulate(mid=95000., capital=10000., steps=1000, spread=10., volatility=5., quantity=.01, fee=2., arrival=.25, limit=.1, seed=42):
    """Synthetic discrete-time spot market; average-cost accounting, no shorting."""
    rng=np.random.default_rng(seed)
    cash=float(capital); inventory=cost_basis=realized=fees=0.; peak=capital
    history=[]; trades=[]
    for t in range(steps):
        bid=mid*(1-spread/20000); ask=mid*(1+spread/20000)
        # Independent hypothetical incoming orders, random ordering within each step.
        for side in rng.permutation(['Buy','Sell']):
            if rng.random()>=arrival: continue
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
        history.append(dict(Step=t+1,Mid=mid,Bid=bid,Ask=ask,Cash=cash,Inventory=inventory,Equity=equity,RealizedPnL=realized,UnrealizedPnL=unrealized,PnL=equity-capital,Fees=fees,Drawdown=equity/peak-1))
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

def main():
    st.title('Market Maker | V3.0')
    page=st.sidebar.radio('Market Maker workspace',['Order book & liquidity','Trading simulation'],key='mm3_page')
    if page=='Trading simulation': simulation_ui()
    else: order_book()

if __name__=='__main__': main()
