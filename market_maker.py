import streamlit as st
import numpy as np
import pandas as pd
import plotly.graph_objects as go

st.title('Market Maker | V1.0')
st.caption('Market microstructure laboratory · Synthetic data only · No orders are transmitted')
asset=st.sidebar.selectbox('Instrument (synthetic)', ['BTC/USD','ETH/USD','SOL/USD'])
base={'BTC/USD':95000.,'ETH/USD':3500.,'SOL/USD':150.}[asset]
mid=st.sidebar.number_input('Reference mid-price',min_value=0.01,value=base,key='mm_mid_'+asset)
spread=st.sidebar.slider('Spread (basis points)',1,100,5)
levels=st.sidebar.slider('Depth levels',5,30,10)
seed=st.sidebar.number_input('Random seed',min_value=0,max_value=1000000,value=42)
rng=np.random.default_rng(seed)
half=mid*spread/20000
step=half/2
bid=mid-half-step*np.arange(levels); ask=mid+half+step*np.arange(levels)
bq=rng.uniform(.1,2,levels); aq=rng.uniform(.1,2,levels)
imb=(bq.sum()-aq.sum())/(bq.sum()+aq.sum())
for col,label,value in zip(st.columns(4),['Mid-price','Best bid','Best ask','Depth imbalance'],[f'${mid:,.4f}',f'${bid[0]:,.4f}',f'${ask[0]:,.4f}',f'{imb:+.1%}']): col.metric(label,value)
st.caption(f'Quoted spread: {spread} bps · Sizes in base-asset units · Imbalance uses displayed levels only')
a,b=st.columns(2)
with a:
    st.subheader('Bids'); st.dataframe(pd.DataFrame({'Price':bid,'Size':bq,'Cumulative size':bq.cumsum()}),hide_index=True,use_container_width=True)
with b:
    st.subheader('Asks'); st.dataframe(pd.DataFrame({'Price':ask,'Size':aq,'Cumulative size':aq.cumsum()}),hide_index=True,use_container_width=True)
fig=go.Figure(); fig.add_scatter(x=bid[::-1],y=bq.cumsum()[::-1],name='Bids',line_color='#36C99A',fill='tozeroy',line_shape='hv'); fig.add_scatter(x=ask,y=aq.cumsum(),name='Asks',line_color='#F47D80',fill='tozeroy',line_shape='hv'); fig.update_layout(template='plotly_dark',title='Cumulative order book depth',xaxis_title='Price (USD)',yaxis_title='Base-asset units'); st.plotly_chart(fig,use_container_width=True)
st.info('This is a reproducible synthetic order book, not exchange quotes or a trading strategy. Live public market data and execution simulation are future upgrades.')
