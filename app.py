"""AXIOM V47 · Streamlit entry point."""
import runpy
import time
from pathlib import Path

import streamlit as st
from auth import expected, verify, allowed
from catalog import CATALOG
from workstation import dashboard

st.set_page_config(page_title="AXIOM | Algo Intelligence", page_icon="◈", layout="wide")
st.markdown("""
<style>
.block-container{max-width:1720px;padding-top:3.05rem;padding-bottom:2rem}
[data-testid=stMainBlockContainer] [data-testid=stVerticalBlock]{gap:.65rem}
[data-testid=stMainBlockContainer] hr{margin:6px 0}
[data-testid=stMain] div[data-testid=stCaptionContainer] p,[data-testid=stSidebar] div[data-testid=stCaptionContainer] p{color:#9eb1c7!important}
[data-testid=stSidebar] button[kind=primary] p,button[data-testid=stBaseButton-primary] p{color:#071b19!important;font-weight:600}
[data-testid=stSidebar] button[kind=primary]{background:#4bd7b4;border-color:#4bd7b4}
[data-testid=stMain] [data-testid=stBaseButton-primary]{background:#4bd7b4;border-color:#4bd7b4}
[data-testid=stSidebar] hr{margin:.5rem 0}
[data-testid=stSidebar]{background:#0c1420;border-right:1px solid #203044}
[data-testid=stSidebarUserContent]{padding-top:1.6rem}
[data-testid=stSidebar] button{border-radius:6px}
[data-testid=stMetric]{background:#101b29;border:1px solid #26364b;border-radius:8px;padding:12px 14px}
[data-testid=stMetricValue]{font-family:ui-monospace,monospace;font-size:clamp(1.1rem,1.6vw,1.55rem);letter-spacing:-.055em}
[data-testid=stPlotlyChart]{border:1px solid #233448;border-radius:9px;overflow:hidden}
h1,h2,h3{letter-spacing:-.04em} h1{font-size:2.05rem!important;padding:.25rem 0 .2rem!important}
[data-testid=stCaptionContainer] p{color:#9fb2c9;line-height:1.5}
.axbrand{letter-spacing:.16em;font-size:1.13rem;font-weight:750;display:flex;align-items:center;gap:12px;margin-bottom:1rem}
.axbrand span{color:#50ddba;font-weight:500;letter-spacing:.07em;font:11px ui-monospace,monospace;margin-left:auto}
.axbar{display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid #293849;
padding:0 0 10px;margin-bottom:12px;font:11px ui-monospace,monospace;letter-spacing:.105em;color:#87a1bb}
.axbar strong{font-weight:600;color:#57d8bb;letter-spacing:.08em}
.axline{font-size:11px;color:#819ab5;font-weight:600;letter-spacing:.14em;padding:12px 0}
.axread{border-left:3px solid #49d9b6;background:#101e2d;padding:12px 16px;color:#ccdaea;
font-size:.9rem;line-height:1.55;margin:0 0 6px}
@media(max-width:700px){.axbar{font-size:9px;letter-spacing:.025em} .block-container{padding-top:3.6rem}}
</style>""",unsafe_allow_html=True)

def navigate(name):
    st.session_state['ax_search']=''
    st.session_state['v37_selection']=name


def access(scope,title):
    if allowed(scope):
        return
    st.title(title)
    secret=expected(scope)
    st.caption('Unlock the market maker workspace.' if scope=='trading' else 'Unlock the research terminal.')
    if secret is None:
        st.warning('Set the workspace password in Streamlit Secrets. The sample sessions are available without a password.')
    else:
        with st.form('gate_'+scope,clear_on_submit=True):
            password=st.text_input('Workspace password',type='password')
            submit=st.form_submit_button('Unlock',type='primary')
        if submit:
            now=time.monotonic()
            if now<st.session_state.get('axiom_retry',0):
                st.error('Wait a moment before retrying.')
            elif verify(password,secret):
                st.session_state['axiom_access']=list(set(st.session_state.get('axiom_access',[]))|{scope})
                st.rerun()
            else:
                st.session_state['axiom_retry']=now+2
                st.error('Incorrect password.')
    st.button('Return to sample session',on_click=navigate,args=('Market maker',))
    st.stop()


pages = ['Market maker','Strategy lab','Market dashboard']
keywords = {'Advanced quantitative research':'SABR Dupire Fokker Planck Wasserstein GARCH Kelly',
    'Advanced market microstructure':'Kyle Hawkes MF-DFA',
    'Statistical strategy diagnostics':'monthly P&L calendar Monte Carlo Kelly',
    'Advanced futures backtesting':'Nasdaq gold NQ GC',
    'Quantitative intelligence dashboard':'globe distribution surface correlation'}
with st.sidebar:
    st.markdown("""<div class="axbrand"><svg width="31" height="28" viewBox="0 0 32 28" aria-hidden="true">
    <path fill="#52debc" d="M0 26 14 2h5L5 26zM11 26l10-17 10 17h-6l-4-7-4 7z"/></svg>AXIOM <span>V47.0</span></div>""",unsafe_allow_html=True)
    st.markdown('<div class="axline">ALGO INTELLIGENCE</div>',unsafe_allow_html=True)
    current=st.session_state.get('v37_selection',pages[0])
    for page in pages:
        st.button(page,on_click=navigate,args=(page,),type='primary' if current in (page,"Trading / "+page) else 'secondary',
                  width='stretch',key='go_'+page)
    st.markdown('<div class="axline">ALL WORKSPACES</div>',unsafe_allow_html=True)
    query=st.text_input('Find a workspace',placeholder='Search risk, options, futures…',
                        label_visibility='collapsed',key='ax_search').strip().lower()
    names=[name for name,(_,group,page) in CATALOG.items() if query in
           (name+' '+group+' '+keywords.get(page,'')).lower()]
    options=pages+names
    if st.session_state.get('v37_selection') not in options:
        st.session_state['v37_selection']=pages[0]
    selection=st.selectbox('Workspace',options,key='v37_selection',label_visibility='collapsed')
    if query:
        st.caption(f'{len(names)} matching classic tools')
    st.divider()
    unlocked=allowed('trading')
    st.caption('Market maker unlocked' if unlocked else 'Sample sessions are open. Unlock for CSV replay and historical data.')
    if not unlocked:
        st.button('Unlock market maker',on_click=navigate,args=('Trading / Market maker',),width='stretch')
    if st.button('Sign out / clear session',width='stretch'):
        if st.session_state.get('customer_token'):
            from customer import api
            try:
                api('POST','/logout')
            except Exception:
                st.warning('Server token revocation failed. The token expires separately.')
        st.session_state.clear()
        st.rerun()
    st.caption('Research and simulation only. No orders are sent to a broker or venue.')

route=CATALOG.get(selection)
for key,page in [('algo184_running','Integrated algorithmic paper trading'),('pro20_running','Professional command center')]:
    if not route or route[2]!=page:
        st.session_state[key]=False
st.markdown('<div class="axbar">AXIOM &nbsp;/&nbsp; ALGO INTELLIGENCE <strong>● &nbsp;SIMULATION</strong></div>',unsafe_allow_html=True)
if route:
    scope,group,page=route
    access(scope,page)
    if group=='Algo intelligence':
        # The shortcut and the password-protected route share the same UI.
        selection=page
    else:
        st.session_state['v37_route']=(group,page)
        runpy.run_path(str(Path(__file__).parent/('quant_terminal.py' if scope=='research' else 'market_maker.py')),run_name='__main__')
        st.stop()
if selection=='Market dashboard':
    dashboard(allow_history=allowed('research') or unlocked)
else:
    from desk47 import maker, lab
    if selection=='Market maker':
        maker(unlocked,navigate)
    else:
        lab(unlocked,navigate)

