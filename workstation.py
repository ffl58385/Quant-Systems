import streamlit as st
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from analytics37 import sample_prices,metrics,transport,bootstrap

@st.cache_data(ttl=900,max_entries=16,show_spinner=False)
def history(symbols):
    import yfinance as yf
    frames=[]
    for s in symbols:
        d=yf.Ticker(s).history(period='2y',interval='1d',auto_adjust=True,timeout=10)
        if d.empty: raise ValueError(f'No data for {s}')
        x=d.Close.iloc[:-1].copy(); x.index=x.index.tz_localize(None).normalize(); frames.append(x.rename(s))
    return pd.concat(frames,axis=1).dropna()

def dashboard(allow_history=False):
    st.title('Market & quantitative intelligence')
    st.caption('Interactive research cockpit · daily observations · no live execution')
    source=st.radio('Data source',['Synthetic demonstration']+(['Historical market data'] if allow_history else []),horizontal=True)
    if source=='Synthetic demonstration': p=sample_prices(); st.info('SIMULATED DATA — not actual prices or investment performance.')
    else:
        symbols=st.multiselect('Instruments',['SPY','QQQ','GLD','TLT','IWM','EWG','EWJ','EWU','MCHI','EWZ','INDA'],default=['SPY','QQQ','GLD','TLT'])
        if not symbols: return
        try: p=history(tuple(symbols))
        except Exception as e: st.error(str(e)); return
        st.caption('Yahoo Finance adjusted daily closes; latest bar omitted conservatively. Not real-time.')
    try: r,eq,dd=metrics(p)
    except ValueError as e: st.error(str(e)); return
    st.caption(f'Aligned sample: {p.index[0].date()} – {p.index[-1].date()} | {len(p)} observations')
    asset=st.selectbox('Focus instrument',list(p.columns)); x=r[asset]; mu=x.mean(); sd=x.std()
    for col,s in zip(st.columns(min(4,len(p.columns))),p.columns[:4]): col.metric(s,f'{p[s].iloc[-1]:,.2f}',f'{r[s].iloc[-1]:+.2%}')
    panels=['Relative performance','Drawdown','Return distribution','Correlation matrix','Return scenario surface','Volatility surface','Fokker–Planck density','Wasserstein transport','Monthly returns','Bootstrap paths','Rolling price range','Global ETF globe']
    chosen=st.multiselect('Dashboard panels',panels,default=panels[:8]); width=st.radio('Layout',[2,3,1],horizontal=True,format_func=lambda n:f'{n} column(s)')
    def chart(fig,title):
        fig.update_layout(template='plotly_dark',title=title,height=340,paper_bgcolor='#101a27',plot_bgcolor='#101a27',margin=dict(l=35,r=20,t=48,b=35),font=dict(size=11)); st.plotly_chart(fig,use_container_width=True,key='v37_'+title)
    def lines(d): return go.Figure([go.Scatter(x=d.index,y=d[c],name=c,mode='lines') for c in d])
    for i in range(0,len(chosen),width):
        for col,panel in zip(st.columns(width),chosen[i:i+width]):
            with col:
                if panel=='Relative performance': chart(lines(eq),'Normalized price (start = 1)')
                elif panel=='Drawdown': chart(lines(dd*100),'Drawdown (%)')
                elif panel=='Return distribution':
                    fig=go.Figure(go.Histogram(x=x*100,histnorm='probability density',nbinsx=40)); z=np.linspace(x.min(),x.max(),120)
                    if sd>0: fig.add_scatter(x=z*100,y=np.exp(-.5*((z-mu)/sd)**2)/(sd*np.sqrt(2*np.pi)*100),name='Normal fit')
                    chart(fig,'Daily return distribution (%)')
                elif panel=='Correlation matrix': chart(go.Figure(go.Heatmap(z=r.corr().values,x=r.columns,y=r.columns,zmin=-1,zmax=1,colorscale='RdBu',reversescale=True)),'Return correlations')
                elif panel=='Return scenario surface':
                    h=np.arange(1,61); z=np.linspace(-3,3,50); chart(go.Figure(go.Surface(x=h,y=z,z=100*(mu*h+sd*np.sqrt(h)*z[:,None]),colorscale='Viridis')),'IID return scenarios (%)')
                elif panel=='Volatility surface':
                    w=np.arange(10,61,5); h=np.arange(1,31); z=np.array([x.rolling(k).std().iloc[-1]*np.sqrt(h)*100 for k in w]); chart(go.Figure(go.Surface(x=h,y=w,z=z,colorscale='Plasma')),'Historical volatility scaling (%)')
                elif panel=='Fokker–Planck density':
                    if sd<=0: st.info('No variation'); continue
                    mu_log=np.log1p(x).mean(); sd_log=np.log1p(x).std(); h=np.arange(1,61); z=np.linspace(-5*sd_log*np.sqrt(60)+min(0,60*mu_log),5*sd_log*np.sqrt(60)+max(0,60*mu_log),160); s=sd_log*np.sqrt(h[:,None]); density=np.exp(-.5*((z-h[:,None]*mu_log)/s)**2)/(s*np.sqrt(2*np.pi)); chart(go.Figure(go.Surface(x=z,y=h,z=density,colorscale='Inferno')),'Constant drift/diffusion density')
                elif panel=='Wasserstein transport':
                    a,b,w=transport(x); fig=go.Figure(); q=(np.arange(len(a))+.5)/len(a)
                    for t in [0,.25,.5,.75,1]: fig.add_scatter(x=(1-t)*a+t*b,y=q,name=f't={t}')
                    chart(fig,f'Quantile transport · W2={w:.5f}')
                elif panel=='Monthly returns':
                    m=(1+x).groupby(x.index.to_period('M')).prod()-1; cal=pd.DataFrame({'year':m.index.year,'month':m.index.month,'r':m.values*100}).pivot(index='year',columns='month',values='r').reindex(columns=range(1,13)); bound=max(.01,np.nanmax(abs(cal.values))); chart(go.Figure(go.Heatmap(z=cal.values,x=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'],y=cal.index.astype(str),zmin=-bound,zmax=bound,colorscale='RdBu',reversescale=True)),'Asset monthly returns (%)')
                elif panel=='Bootstrap paths':
                    paths=bootstrap(x); fig=go.Figure();
                    for row in paths[:35]: fig.add_scatter(y=row,mode='lines',line=dict(color='rgba(72,216,174,.18)',width=1),showlegend=False)
                    for q in [.05,.5,.95]: fig.add_scatter(y=np.quantile(paths,q,axis=0),name=str(q))
                    chart(fig,'Block bootstrap · normalized wealth'); st.caption(f'Sample-conditional loss frequency: {(paths[:,-1]<1).mean():.1%}; not a forecast.')
                elif panel=='Rolling price range':
                    s=p[asset]; chart(lines(pd.DataFrame({'Close':s,'Prior 20 close high':s.rolling(20).max().shift(1),'Prior 20 close low':s.rolling(20).min().shift(1)})),'Prior rolling close range')
                else:
                    iso={'SPY':'USA','EWG':'DEU','EWJ':'JPN','EWU':'GBR','MCHI':'CHN','EWZ':'BRA','INDA':'IND'}; names=[s for s in p if s in iso]; rank=(p.iloc[-1]/p.iloc[-21]-1)*100
                    if not names: st.info('Select country ETF proxies.'); continue
                    fig=go.Figure(go.Choropleth(locations=[iso[s] for s in names],z=[rank[s] for s in names],text=names,colorscale='RdBu',reversescale=True,zmid=0)); fig.update_geos(projection_type='orthographic',showocean=True,oceancolor='#080d15',bgcolor='#101a27'); chart(fig,'20-session ETF proxy returns (%)')
    st.caption('Scenario surfaces use historical estimates, not implied volatility. Dedicated SABR, Dupire, futures and strategy P&L tools are available via workspace search. Monthly returns here are asset returns, not strategy P&L.')
    st.download_button('Export aligned prices',p.to_csv(),'axiom37_prices.csv'); st.download_button('Export daily returns',r.to_csv(),'axiom37_returns.csv')
