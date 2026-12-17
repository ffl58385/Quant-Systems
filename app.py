import time, runpy
from pathlib import Path
import streamlit as st
from auth import expected, verify, allowed
from catalog import CATALOG
from workstation import dashboard
st.set_page_config(page_title='AXIOM | Institutional Workstation',page_icon='◈',layout='wide')
st.markdown('''<style>
.block-container{max-width:1800px;padding-top:1.6rem;padding-bottom:2rem}
[data-testid="stSidebar"]{background:#101722;border-right:1px solid #273548}
[data-testid="stMetric"]{background:#101a27;border:1px solid #273548;border-radius:6px;padding:12px}
[data-testid="stMetricValue"]{font-family:ui-monospace,monospace;font-size:1.45rem}
[data-testid="stPlotlyChart"]{border:1px solid #273548;border-radius:6px;overflow:hidden}
h1,h2,h3{letter-spacing:-.035em}.axbar{border-bottom:1px solid #273548;padding:8px 0 14px;font-weight:700;letter-spacing:.12em;color:#48d8ae}.axbar small{color:#9aafc5;font-weight:400;letter-spacing:.08em}
</style><div class="axbar">◈ AXIOM <small> / INSTITUTIONAL WORKSTATION / V37.0</small></div>''',unsafe_allow_html=True)
st.sidebar.title('◈ AXIOM')
st.sidebar.caption('RESEARCH / SIMULATION · V37')
query=st.sidebar.text_input('Find a workspace',placeholder='SABR, risk, futures…')
keywords={'Advanced quantitative research':'SABR Dupire Fokker Planck Wasserstein GARCH Kelly','Advanced market microstructure':'Kyle Hawkes MF-DFA','Statistical strategy diagnostics':'monthly P&L calendar Monte Carlo Kelly','Advanced futures backtesting':'Nasdaq gold NQ GC','Quantitative intelligence dashboard':'globe distribution surface correlation'}
options=['Workstation dashboard']+[name for name,(scope,group,page) in CATALOG.items() if query.lower() in (name+' '+group+' '+keywords.get(page,'')).lower()]
if st.session_state.get('v37_selection') not in options: st.session_state['v37_selection']=options[0]
selection=st.sidebar.selectbox('Workspace',options,key='v37_selection')
route=CATALOG.get(selection)
for key,page in [('algo184_running','Integrated algorithmic paper trading'),('pro20_running','Professional command center')]:
    if not route or route[2]!=page: st.session_state[key]=False
if st.sidebar.button('Sign out / clear session'):
    if st.session_state.get('customer_token'):
        from customer import api
        try: api('POST','/logout')
        except Exception: st.warning('Server token revocation failed; token expires separately.')
    st.session_state.clear(); st.rerun()
if route:
    scope,group,page=route
    if not allowed(scope):
        st.title(page); secret=expected(scope)
        if secret is None: st.warning('Configure the existing workspace password in Streamlit Secrets.'); st.stop()
        with st.form('v37_login',clear_on_submit=True):
            password=st.text_input('Workspace password',type='password'); submit=st.form_submit_button('Unlock')
        if submit:
            now=time.monotonic()
            if now<st.session_state.get('axiom_retry',0): st.error('Wait before retrying.')
            elif verify(password,secret):
                st.session_state['axiom_access']=list(set(st.session_state.get('axiom_access',[]))|{scope}); st.rerun()
            else: st.session_state['axiom_retry']=now+2; st.error('Incorrect password.')
        st.stop()
    st.session_state['v37_route']=(group,page)
    runpy.run_path(str(Path(__file__).parent/('quant_terminal.py' if scope=='research' else 'market_maker.py')),run_name='__main__')
else:
    dashboard(allow_history=allowed('research') or allowed('trading'))
