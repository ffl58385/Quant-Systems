"""UI layer for the V47 research and execution simulators."""
from dataclasses import asdict,replace
from io import BytesIO
import hashlib
import importlib.util
import json
import zipfile

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from maker47 import Limits,SCENARIOS,sample_tape,run,summary
from markets47 import BOOKS,FX,BASKETS,DAILY,demo_prices,historical,load_daily

GREEN,BLUE,RED,GOLD,GRAY = '#4cdec0','#70a6ff','#ff7d90','#e9bb72','#8198b4'


def chart(fig,title,key,height=325,fmt=None):
    fig.update_layout(template='plotly_dark',height=height,hovermode='x unified',
        title=dict(text=title,font=dict(size=14,color='#e2ebf6'),x=.025,y=.94),
        font=dict(size=11,color='#a8bcd2'),margin=dict(l=14,r=18,t=55,b=15),
        paper_bgcolor='#0e1927',plot_bgcolor='#0e1927',colorway=[GREEN,BLUE,RED,GOLD,GRAY],
        legend=dict(orientation='h',yanchor='top',y=-.12,font_size=11))
    fig.update_yaxes(gridcolor='#233347',zerolinecolor='#40526a',tickformat=fmt,nticks=6)
    fig.update_xaxes(showgrid=False,nticks=6)
    st.plotly_chart(fig,width='stretch',key='ax47_'+key,theme=None,
                    config={'displaylogo':False,'scrollZoom':False})


def lines(d,title,key,height=320,fmt=None):
    f=go.Figure()
    for s in d:
        f.add_scatter(x=d.index,y=d[s],name=str(s),mode='lines',line_width=1.8)
    f.update_layout(showlegend=len(d.columns)>1)
    chart(f,title,key,height,fmt)


def note(message):
    st.markdown('<div class="axread">'+message+'</div>',unsafe_allow_html=True)


def fmt_usd(x):
    return ('−' if x<0 else '')+f'${abs(x):,.2f}'


def table(d,formats=None,hide=False):
    st.dataframe(d.style.format(formats or {},na_rep='—',precision=3),
                 hide_index=hide,width='stretch')


def pack(meta,files):
    buf=BytesIO()
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('settings.json',json.dumps(meta,indent=2,default=str))
        for name,d in files.items():
            z.writestr(name+'.csv',d.to_csv(index=not isinstance(d.index,pd.RangeIndex)))
    return buf.getvalue()


def fingerprint(d):
    return hashlib.sha256(d.to_csv(index=True).encode()).hexdigest()


def cost_default(s):
    b = BOOKS[s]
    if b.group=='Futures':
        return 0.,1.50
    if s in FX:
        return .025,0.
    return 0.,.001


def maker_controls(sym):
    b=BOOKS[sym]
    fee,unit=cost_default(sym)
    with st.expander('Quote size, costs & risk limits'):
        a,c,d,e=st.columns(4)
        qty=a.number_input('Size in clips',1,10,1)
        inv=c.number_input('Max inventory in clips',1,50,5)
        gross=d.number_input('Max gross USD',1.,1e9,1500000.,step=10000.)
        gamma=e.number_input('Risk aversion',.01,1.,.08,.01)
        a,c,d,e=st.columns(4)
        latency=a.slider('Quote delay · events',1,10,1)
        queue=c.slider('Queue ahead at touch',0.,1.,.6,.05)
        fee=d.number_input('Fee · bps per side',0.,30.,fee,.005,format='%.3f',key='bps_'+sym)
        unit=e.number_input('USD per unit / side',0.,100.,unit,.001,format='%.4f',key='unit_'+sym)
        a,c,d,e=st.columns(4)
        loss=a.number_input('Session loss stop · USD',.01,1e8,250.,step=10.)
        draw=c.number_input('Drawdown stop · USD',.01,1e8,350.,step=10.)
        gap=d.number_input('Stale gap · ms',1,3600000,2500,step=100)
        jump=e.number_input('Jump pause · ticks',1,500,15)
        a,c,d,e=st.columns(4)
        maxspr=a.number_input('Max spread · ticks',1,200,12)
        rate=c.number_input('Quote updates / sec',1,10000,40)
        life=d.number_input('Quote life · events',1,50,8)
        fixed=e.number_input('Fixed half-spread · ticks',.5,25.,1.5,.5)
        hedge=st.checkbox('Reduce inventory at 80% of its limit using displayed liquidity',True)
        st.caption('One clip is '+f'{b.unit:,} '+('base currency units' if sym in FX else
                   'contract' if b.group=='Futures' else 'shares')+
                   '. Fee assumptions are illustrative. Both quote policies share the same risk controls.')
    return Limits(qty,inv,gross,loss,draw,latency,queue,gamma,fee,unit,gap,jump,maxspr,life,rate,fixed,hedge)


def replay_inspector(h,f,sym):
    b=BOOKS[sym]
    decimals=max(1,len(str(f'{b.tick:.6f}').rstrip('0').split('.')[-1]))
    i=st.slider('Inspect event',0,len(h)-1, max(0,len(h)-3),key='play'+sym+str(len(h)))
    sub=h.iloc[max(0,i-100):i+1]
    trades=f[(f.event>=sub.index[0])&(f.event<=i)]
    row=h.iloc[i]
    a,c=st.columns([2.3,1])
    with a:
        fig=go.Figure()
        for name,field,color in [('Mid','mid','#dde7f2'),('Bid','next_bid',GREEN),('Ask','next_ask',RED)]:
            fig.add_scatter(x=sub.event,y=sub[field],name=name,mode='lines',line_shape='hv',
                            line=dict(color=color,width=1.7 if name=='Mid' else 1.25))
        for side,color,symbol in [('Buy',GREEN,'triangle-up'),('Sell',RED,'triangle-down')]:
            picked=trades[trades.side==side]
            if not picked.empty:
                fig.add_scatter(x=picked.event,y=picked.price,mode='markers',name=side,
                    marker=dict(color=color,size=9,symbol=symbol,line=dict(color='#0e1927',width=1)))
        chart(fig,'Quote decisions & fills  /  '+sym,'inspector',337,f'.{decimals}f')
    with c:
        st.markdown('**Quote at event '+str(i)+'**')
        st.caption(row.time.strftime('%H:%M:%S.%f')[:-3]+' UTC  ·  '+row.status)
        def price(p):
            return '—' if pd.isna(p) else f'{p:,.{decimals}f}'
        def cell(label,val,color):
            return f'<div style="display:flex;justify-content:space-between;padding:6px 0;border-bottom:1px solid #233448;font-size:.87rem"><span style="color:#9db2ca">{label}</span><span style="font:14px monospace;color:{color}">{val}</span></div>'
        html = cell('New bid',price(row.next_bid),GREEN)+cell('New ask',price(row.next_ask),RED)
        html += cell('Inventory',f'{row.inventory:+,}','white')+cell('Book imbalance',f'{row.imbalance:+.1%}',BLUE)
        html += cell('Fair value¹',price(row.microprice),'white')+cell('Reservation',price(row.reservation),GOLD)
        html += cell('Net P&L',fmt_usd(row.pnl_usd),GREEN if row.pnl_usd>=0 else RED)
        st.markdown(html,unsafe_allow_html=True)
        st.caption('¹ Top-of-book microprice')
    if row.status=='Quoting':
        inv=('Long inventory moves both quotes lower to favor selling.' if row.inventory>0 else
             'Short inventory moves both quotes higher to favor buying.' if row.inventory<0 else
             'Inventory is flat, so there is no position adjustment.')
        note(f'<b>Why this quote?</b> &nbsp; {inv} The estimated half-spread is {row.half_ticks:.2f} ticks before rounding. Rising volatility or unfavorable moves after fills can widen it.')
    else:
        note('Quote status &nbsp; <b>'+row.status+'</b>. Check the risk log for the sequence of events.')
    st.caption('The chart shows proposed quotes. Fills belong to earlier decisions. Move the slider to inspect a different point in the completed replay.')


def maker(unlocked,navigate):
    st.title('Market maker')
    st.caption('Replay a trading session and compare adaptive quotes with a fixed spread.')
    a,c,d=st.columns([1.5,1.05,.8])
    sym=a.selectbox('Instrument',list(BOOKS),format_func=lambda s:s+'  ·  '+BOOKS[s].description,key='m_symbol')
    b=BOOKS[sym]
    options=list(SCENARIOS)+(['Event CSV'] if unlocked else [])
    scenario=c.selectbox('Session',options,key='m_scenario')
    seed=d.number_input('Sample seed',1,99999,47,disabled=scenario=='Event CSV')
    file=None
    if scenario=='Event CSV':
        file=st.file_uploader('Single-instrument event file · up to 50,000 events',type='csv',key='tape_'+sym)
    with st.expander('Import an event file & view instrument details'):
        st.write(' · '.join([b.group,b.description,'Tick '+f'{b.tick:.6f}'.rstrip('0'),
                            'Multiplier '+str(b.multiple),'Clip '+f'{b.unit:,}']))
        if sym in FX:
            st.caption('Quotes are in the second currency per unit of the first. Positions are in base units. Profit and fees convert to USD at each reference mid. No overnight carry is modeled.')
        st.caption('A row contains an aggressor print followed by the updated best bid and ask. B means buyer, S means seller. Use a dash and zeros for book-only rows. Enter UTC times, increasing sequence numbers and native quantities.')
        st.download_button('Download sample events',sample_tape(sym,n=500).to_csv(index=False),
                           'events_'+sym.replace('/','')+'.csv','text/csv')
        if not unlocked:
            st.button('Unlock CSV replay',on_click=navigate,args=('Trading / Market maker',))
    limits=maker_controls(sym)
    if scenario=='Event CSV' and file is None:
        st.info('Upload events using the template above.')
        return
    try:
        if file is not None and file.size>20_000_000:
            raise ValueError('Maximum event file size is 20 MB.')
        tape=pd.read_csv(file,nrows=50001) if file is not None else sample_tape(sym,scenario,seed=seed)
        key=(sym,scenario,seed,limits,fingerprint(tape))
        if st.session_state.get('maker_key')!=key:
            h,f=run(tape,sym,limits)
            baseline,bf=run(tape,sym,limits,adaptive=False)
            st.session_state['maker_result']=(h,f,baseline,bf)
            st.session_state['maker_key']=key
        h,f,baseline,bf=st.session_state['maker_result']
    except (ValueError,TypeError,OverflowError,KeyError,pd.errors.ParserError) as exc:
        st.error('Replay stopped. '+str(exc))
        return
    info=summary(h,f)
    base=summary(baseline,bf)
    result=h.iloc[-1]
    source='IMPORTED EVENTS' if file is not None else 'SYNTHETIC EVENTS'
    st.caption(f'{source}   /   {len(tape):,} observations   /   1 clip = {b.unit:,} units   /   simulated fills   /   USD reporting')
    if result.status in ('Loss limit','Drawdown limit','Notional limit'):
        st.error(result.status+' reached. Quoting stopped for the rest of this replay.')
    if result.inventory:
        st.warning(f'{result.inventory:+,} units still open. The final mark includes this remaining exposure.')
    if not h.revisions.max():
        st.warning('No quotes were sent. Check size, spread, input quality and risk limits.')
    a,c,d,e=st.columns(4)
    a.metric('Net P&L · USD',fmt_usd(result.pnl_usd))
    c.metric('vs. fixed spread',fmt_usd(result.pnl_usd-base['Net USD']))
    d.metric('Maker fills',f"{info['Maker fills']:,}")
    e.metric('Max drawdown',fmt_usd(h.drawdown.max()))
    one,two,three,four=st.tabs(['Quote replay','Performance','Risk log','Fills & export'])
    stress=st.session_state.get('stress47')
    stress_data=stress[1] if stress and stress[0]==key else None
    with one:
        replay_inspector(h,f,sym)
    with two:
        lines(pd.DataFrame({'Adaptive':h.pnl_usd,'Fixed':baseline.pnl_usd}),'Net P&L in USD by event','mm_eq')
        st.markdown('**Where the money went**')
        x,y,z,t=st.columns(4)
        for slot,name,value in zip([x,y,z,t],['Passive edge','Inventory moves','Hedges & exits','Fees'],
                                   [result.passive_edge,result.inventory_move,result.taker_edge,-result.fees]):
            slot.metric(name,fmt_usd(value))
        grid=pd.DataFrame({'Adaptive':info,'Fixed':base})
        table(grid)
        st.caption('Passive edge uses the mid just before each print. Markout measures signed value five events after the fill, before fees. A negative value means the price moved through the fill against the maker. Unobserved horizons are excluded.')
        st.markdown('**Execution stress test**')
        st.caption('Replay both policies under the same cost, delay and queue assumptions. Measures sensitivity on this one tape.')
        if st.button('Run five stress checks'):
            from maker47 import challenge
            with st.spinner('Replaying both policies…'):
                stress_data=challenge(tape,sym,limits)
                st.session_state['stress47']=(key,stress_data)
        if stress_data is not None:
            delta=stress_data['Difference USD']
            note(f'The adaptive policy finished ahead of the fixed spread in <b>{int((delta>0).sum())} of 5</b> settings. Worst relative result &nbsp; <b>{fmt_usd(delta.min())}</b>.')
            table(stress_data)
            st.caption('DD measures the largest peak-to-trough decline in USD. A remaining position is marked at the final midpoint.')
    with three:
        lines(h[['inventory']].rename(columns={'inventory':'Units'}),'Signed inventory · native units','mm_inventory',260)
        lines(h[['drawdown']].rename(columns={'drawdown':'USD'}),'Drawdown · USD','mm_dd',235)
        log=h[~h.status.isin(['Quoting','Session end','Run-off'])].copy()
        if log.empty:
            st.success('No pauses or stops during this replay.')
        else:
            st.write('Events by reason',log.status.value_counts().to_dict())
            st.dataframe(log[['event','time','status','inventory','gross_usd','pnl_usd']].head(200),hide_index=True,width='stretch')
        st.caption('A stale or missing update cancels simulated quotes and starts a pause. Loss, drawdown and notional stops stay active. Exit attempts use available size at the touch. Losses can exceed limits.')
        if st.button('Test emergency stop on this tape'):
            stopped,orders=run(tape,sym,replace(limits,stop=True))
            if orders.empty and not stopped.revisions.max():
                st.success('Emergency stop passed. No quotes or fills in the stopped replay.')
            else:
                st.error('Emergency stop test failed.')
    with four:
        st.caption('The last 150 executions appear below. The full audit file includes the input, settings, decisions, fills and both policies.')
        st.dataframe(f.tail(150),hide_index=True,width='stretch')
        meta=dict(version=47,simulation=True,instrument=sym,source=source,scenario=scenario,
                  seed=seed if file is None else None,limits=asdict(limits),contract=asdict(b),input_sha256=key[-1])
        if st.button('Prepare replay file'):
            st.session_state['replay_zip']=(key,pack(meta,{'events':tape,'adaptive':h,'adaptive_fills':f,
                                                         'fixed':baseline,'fixed_fills':bf,'comparison':pd.DataFrame({'Adaptive':info,'Fixed':base}),**({'stress':stress_data} if stress_data is not None else {})}))
        ready=st.session_state.get('replay_zip')
        if ready and ready[0]==key:
            st.download_button('Download replay ZIP',ready[1],'axiom47_replay.zip','application/zip')
    with st.expander('How the quote engine works'):
        st.write('The adaptive policy starts from the midpoint, tilts toward the size-weighted microprice and shifts down for long inventory or up for short inventory. It estimates volatility, print frequency and the fraction of prints reaching past the touch. It uses these inputs to adjust the spread, along with fees and recent adverse moves.')
        st.write('Each side must wait for the configured delay. A trade at the limit consumes modeled queue size first. A print through the limit can fill up to its reported size. A quote behind the best price needs a strict trade-through. The engine rejects marketable arrivals. The fixed baseline uses the same tape, queue rules, costs and risk limits.')
        st.caption('Educational approximation of Avellaneda–Stoikov. Queue position, matching, timing and taker exits are assumptions. This replay cannot reconstruct hidden liquidity, venue rules, price impact or real execution quality.')



@st.cache_data(ttl=900,max_entries=8,show_spinner=False)
def download_history(symbols):
    return historical(symbols)


def close_template(symbols):
    p,v=demo_prices(symbols,n=420)
    for s in symbols:
        if v[s].notna().any():
            p[s+'_volume']=v[s]
    return p.to_csv()


def lab(unlocked,navigate):
    from research47 import Settings,evaluate
    st.title('Strategy lab')
    st.caption('Test on later dates, compare trading costs and trace each decision to the data available at the time.')
    a,c,d=st.columns([1.25,1.05,1.05])
    group=a.selectbox('Universe',list(BASKETS))
    names=list(BASKETS[group])
    source=c.selectbox('Price source',['Synthetic daily data']+(['Daily CSV','Yahoo Finance'] if unlocked else []))
    upload=fact_file=None
    if source=='Daily CSV':
        upload=st.file_uploader('Adjusted closes or FX rates · one row per date',type='csv')
        if upload is not None:
            try:
                if upload.size>10_000_000:
                    raise ValueError('Use a price file up to 10 MB.')
                p,v=load_daily(upload)
                names=list(p.columns)
            except (ValueError,TypeError,KeyError,OverflowError) as exc:
                st.error(str(exc))
                return
    main=d.selectbox('Focus instrument',names)
    rest=[s for s in names if s!=main]
    a,c=st.columns([1,2.6])
    peer=a.selectbox('Pairs test against',rest)
    symbols=tuple([main,peer]+[s for s in rest if s!=peer])
    c.caption(('The CSV sets your universe. ' if upload is not None else '')+
              'Comparison basket · '+'   /   '.join(symbols))
    c.caption('FX quotes use base / quote order. Commodity funds track gold, silver, oil, copper or agriculture. Japanese equities use USD listings or funds.')
    with st.expander('Price templates & optional factors'):
        st.caption('Select a universe above to download an example. Upload at least 380 common dates. Supported price columns are '+', '.join(DAILY)+'. Use the same close convention throughout.')
        st.download_button('Download price template',close_template(symbols),'daily_template.csv','text/csv')
        st.caption('Optionally add carry_pct as a signed annual percentage for a long position, plus value, quality or macro scores where higher is stronger. Use the date each observation became public. It enters on the next available day and carries forward.')
        template=pd.DataFrame({'asof':['2023-02-01']*len(symbols),'symbol':symbols,
                               'carry_pct':0.,'value':0.,'quality':0.,'macro':0.})
        st.download_button('Download factor template',template.to_csv(index=False),'factors_template.csv','text/csv')
        if unlocked:
            fact_file=st.file_uploader('Optional dated factors',type='csv')
        else:
            st.button('Unlock historical data and CSV',on_click=navigate,args=('Trading / Strategy lab',))
    # XGBoost is an optional accelerator on systems without a suitable native wheel.
    available=importlib.util.find_spec('xgboost') is not None
    with st.expander('Trading costs, training & exposure'):
        a,b,c,d=st.columns(4)
        fee=a.number_input('Fees · bps / side',0.,50.,.2,.1)
        spread=b.number_input('Half spread · bps',0.,100.,.5,.1)
        slip=c.number_input('Slippage · bps',0.,100.,.5,.1)
        borrow=d.number_input('Stock borrow % / year',0.,50.,2.,.25)
        a,b,c,d=st.columns(4)
        cap=a.slider('Gross target cap %',10,100,100,5)
        vol=b.slider('Focus volatility target %',2,40,10)
        refit=c.selectbox('Refit interval · rows',[63,42,126])
        trigger=d.slider('ML threshold %',51,75,55)
        a,b,c=st.columns(3)
        entry=a.slider('Pair entry |z|',1.,3.,1.75,.25)
        pval=b.selectbox('Screen p-value',[.05,.01,.10])
        seed=c.number_input('Synthetic seed',1,100000,47,disabled=source!='Synthetic daily data')
        use_x=st.checkbox('Add XGBoost to the three core classifiers',available,disabled=not available)
        if not available:
            st.caption('XGBoost is optional. This installation uses logistic regression, random forest and gradient boosting.')
    cfg=Settings(fee,spread,slip,borrow,cap/100,vol/100,refit,entry,trigger/100,pval,use_x)
    sig=(symbols,source,cfg,seed,upload.file_id if upload else '',fact_file.file_id if fact_file else '')
    launch=st.button('Run comparison',type='primary',disabled=source=='Daily CSV' and upload is None)
    if launch:
        st.session_state.pop('lab_result',None)
        try:
            with st.spinner('Fitting only on prior data and replaying later sessions…'):
                if source=='Synthetic daily data':
                    p,v=demo_prices(symbols,seed=seed)
                elif source=='Yahoo Finance':
                    p,v=download_history(symbols)
                else:
                    p,v=p[list(symbols)],v[list(symbols)]
                if fact_file is not None and fact_file.size>10_000_000:
                    raise ValueError('Factor files must be 10 MB or smaller.')
                facts=pd.read_csv(fact_file,nrows=50001) if fact_file else None
                result=evaluate(p,v,cfg,facts)
                st.session_state['lab_result']=(sig,p,v,facts,result)
        except Exception as exc:
            st.error('Comparison unavailable. '+str(exc))
            return
    result=st.session_state.get('lab_result')
    if not result or result[0]!=sig:
        note('<b>Start with a benchmark.</b> &nbsp; Run the comparison to see six strategies, two portfolio rules and the same basket held at equal weights. The first 252 rows are reserved for training and warm-up.')
        return
    _,p,v,facts,res=result
    show_lab(p,v,cfg,facts,res,source,seed)


def show_lab(p,v,cfg,facts,res,source,seed):
    from research47 import BENCH,stress_band,sensitivities
    main,peer=p.columns[:2]
    net=res['net']
    states=res['states']
    folds=res['folds']
    score=res['scores']
    st.caption(f'{source.upper()}   /   {len(net)} out-of-sample periods   /   {net.index[0].date()} to {net.index[-1].date()}   /   {len(folds)} walk-forward folds   /   {(cfg.fee+cfg.half_spread+cfg.slip):.2f} bps per side')
    if source=='Yahoo Finance':
        st.caption('Adjusted daily closes from Yahoo Finance, latest row per instrument excluded. Calendar dates are aligned across markets. Closing times can differ. Vendor prices can be revised.')
    if source=='Synthetic daily data':
        st.caption('Generated prices · These figures illustrate the method only.')
    if any(s in FX for s in p) and (facts is None or 'carry_pct' not in facts):
        st.caption('No carry file supplied. FX results exclude overnight interest differences.')
    a,b=st.columns([1,2.2])
    focus=a.selectbox('Inspect a strategy',list(res['targets']),index=list(res['targets']).index('Risk blend'))
    pick=score.loc[focus]
    alpha=pick['Net return']-score.loc[BENCH,'Net return']
    b.caption('The selection controls the charts and diagnostics below. The ranking is descriptive. The portfolio rules can only use previously settled results.')
    a,b,c,d=st.columns(4)
    a.metric('Net return',f"{pick['Net return']:+.2%}")
    b.metric('vs. equal weight',f'{alpha*100:+.2f} pp')
    c.metric('Max drawdown',f"{pick['Max drawdown']:.2%}")
    d.metric('With double costs',f"{pick['Double cost']:+.2%}")
    one,two,three,four=st.tabs(['Comparison','Model decisions','Portfolio','Validation & export'])
    with one:
        eq=(1+net).cumprod()
        shown=list(dict.fromkeys([focus,BENCH,'Adaptive selector']))
        lines(eq[shown],'Growth of $1 after costs','growth',300,'.3f')
        st.markdown('**Out-of-sample results**')
        cols=['Net return','Max drawdown','Sharpe','Double cost','Volatility','Daily ES 5%','Turnover','DSR']
        table(score[cols],{s:('{:.2f}' if s=='Sharpe' else '{:.1f}×' if s=='Turnover' else '{:.2%}') for s in cols})
        st.caption('Sharpe uses 252 periods per year and zero cash yield. Daily ES is the average return in the worst 5% of periods. Double cost keeps the same targets and doubles one-way costs. A blank ratio means the sample was unsuitable.')
        lines((eq[shown]/eq[shown].cummax().clip(lower=1)-1),'Drawdowns','dd',245,'.1%')
    with two:
        st.markdown('**Market state · '+main+'**')
        state=states.iloc[-1]
        note(f'On {states.index[-1].date()}, the most likely state was <b>{state.idxmax().lower()}</b> ({state.max():.0%} model weight). The selector scales down when the high-volatility weight rises.')
        fig=go.Figure()
        for name,color in zip(states,[RED,GRAY,GREEN,GOLD]):
            fig.add_scatter(x=states.index,y=states[name],stackgroup='states',name=name,line_color=color,line_width=.4)
        chart(fig,'Filtered state weights · decision dates','hmm',260,'.0%')
        st.caption('A four-state hidden Markov model fits returns, 10-day average returns and 21-day volatility on each training window. State names describe relative historical behavior.')
        st.markdown(f'**Pairs screen · {main} and {peer}**')
        passed=int(folds['Pair enabled'].sum())
        st.write(f'{passed} of {len(folds)} windows passed the cointegration and hedge-ratio checks. A failed window keeps the pair in cash.')
        lines(res['pair'][['Z']],'Standardized Kalman innovation','spread',240)
        st.caption('The Engle–Granger screen uses prior log prices. The hedge ratio changes with each observation. Entry requires a large deviation. The position exits near equilibrium or at an extreme deviation.')
        st.markdown('**Direction models**')
        table(res['accuracy'],{'Directional accuracy':'{:.2%}','Brier score':'{:.4f}'},True)
        st.caption('The vote averages the model scores. The base rate is the prior training share of positive returns. A lower Brier score means smaller probability errors. Model scores can be poorly calibrated.')
        st.markdown('**Factor ranks at the final decision**')
        table(res['factors'].sort_values('Score',ascending=False))
        st.caption('The score averages available ranks from −1 to +1. Volume is used where supplied. Missing data stays blank. The portfolio refreshes every five sessions.')
    with three:
        lines(res['weights'],'Risk blend · strategy weights','weights',300,'.0%')
        lines(res['selector'],'Adaptive selector · strategy weights','selector',300,'.0%')
        st.caption('Both allocations begin at equal weights. After at least 63 settled observations, the risk blend minimizes regularized variance with a 40% cap when three varying strategies are available. The selector holds up to two positive trailing Sharpe strategies. Unused weight stays in cash.')
        weights=res['targets'][focus]
        a,b=st.columns([1,1.5])
        with a:
            st.markdown('**Last tested target**')
            st.caption(str(weights.index[-1].date())+' · signed USD weights')
            table(weights.tail(1).T.rename(columns={weights.index[-1]:'Weight'}),{'Weight':'{:+.2%}'})
        with b:
            lines(pd.DataFrame({'Gross':weights.abs().sum(1),'Net':weights.sum(1)}),'Exposure at decision','exposure',270,'.0%')
        cross=sensitivities(p)
        if not cross.empty:
            st.markdown('**FX and fund relationships**')
            table(cross,hide=True)
            st.caption('Contemporaneous 63-session sensitivity of FX returns to each fund. USD/CAD rises when CAD weakens. Select Cross-asset to compare more pairs. Correlation can change over time.')
    with four:
        pbo=res['pbo']
        text=f'{pbo:.0%}' if np.isfinite(pbo) else 'Unavailable'
        st.markdown('**Selection risk**')
        st.write(f'Estimated backtest overfitting frequency · {text} across {res["splits"]} usable combinations.')
        st.caption('Six blocks of out-of-sample returns are recombined for this diagnostic. It counts how often the best strategy on half the blocks ranked at or below the median on the other half. DSR in the table adjusts Sharpe evidence for skew, kurtosis and the number of varying strategies tested here. Overlapping samples, correlated strategies and further trials limit both diagnostics.')
        band=stress_band(net[focus])
        lines(band,'Block bootstrap · cumulative return percentiles','bootstrap',270,'.0%')
        st.caption('1,500 paths, 10-row blocks, up to 252 periods. Percentiles summarize resampled history. They are not prediction intervals.')
        st.markdown('**Training and test calendar**')
        table(folds,{'Pair p':'{:.4f}'},True)
        st.caption('Models fit using outcomes available before the first decision. Each target is applied at the following close and earns the next close-to-close return. The final liquidation is charged. Dates are common observations across all assets.')
        st.caption('Each archive includes the daily inputs, settings, full calendar, model outputs, targets, costs and returns. Exported index dates are decision dates for signals and settlement dates for profit and loss.')
        data={s:res[s] for s in ['net','stress','scores','states','pair','predictions','folds','factors','weights','selector','accuracy']}
        data.update({'prices':p,'volumes':v,'bootstrap_'+focus:band})
        data['daily_input']=pd.concat([p,v.dropna(axis=1,how='all').add_suffix('_volume')],axis=1)
        if facts is not None:
            data['factor_input']=facts
        for grp in ['targets','pnl']:
            data.update({grp+'/'+s:d for s,d in res[grp].items()})
        meta={'version':47,'source':source,'settings':asdict(cfg),'simulation':True,
              'seed':seed if source=='Synthetic daily data' else None,'instruments':list(p),
              'price_sha256':fingerprint(p),'CSCV_splits':res['splits'],
              'PBO':pbo if np.isfinite(pbo) else None}
        st.download_button('Download research ZIP',pack(meta,data),'axiom47_research.zip','application/zip')

