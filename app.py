import streamlit as st
import runpy
from pathlib import Path
import time
from auth import verify

st.set_page_config(page_title='Quant Systems', page_icon='📈', layout='wide')
ROOT=Path(__file__).resolve().parent
platforms={'Quant Terminal':('TERMINAL_PASSWORD','quant_terminal.py'), 'Market Maker':('MARKET_MAKER_PASSWORD','market_maker.py')}
active=st.session_state.get('qs_active')
if active in platforms:
    if st.sidebar.button('Log out / Switch workstation', key='qs_logout'):
        st.session_state.clear()
        st.rerun()
    runpy.run_path(str(ROOT/platforms[active][1]),run_name='__main__')
    st.stop()
st.markdown('''<style>.block-container{max-width:950px;padding-top:10vh;} [data-testid="stSidebar"]{display:none;} [data-testid="stForm"]{background:#171F2B;padding:1.4rem;border-radius:12px;}</style>''',unsafe_allow_html=True)
st.markdown('**QUANT SYSTEMS / V1.0**')
st.title('Financial Intelligence & Quantitative Trading')
st.caption('Private workstations · Select your platform')
cols=st.columns(2)
for col,(name,description) in zip(cols,[('Quant Terminal','Equity research · Valuation · Econometrics · Portfolio analytics'),('Market Maker','Order book · Liquidity · Market microstructure')]):
    with col:
        with st.container(border=True):
            st.subheader(name); st.write(description)
            if st.button('Access '+name,key='select_'+name,use_container_width=True):
                st.session_state['qs_selected']=name
selected=st.session_state.get('qs_selected')
if selected in platforms:
    st.subheader(selected+' — Secure access')
    try: expected=st.secrets[platforms[selected][0]]
    except Exception: expected=None
    if not isinstance(expected,str) or not expected:
        st.error('Access is not configured. Contact the administrator.'); st.stop()
    with st.form('qs_login_'+selected,clear_on_submit=True):
        entered=st.text_input('Password',type='password')
        submitted=st.form_submit_button('Unlock workstation')
    if submitted:
        now=time.monotonic()
        if now < st.session_state.get('qs_retry',0): st.error('Please wait before retrying.')
        elif verify(entered,expected):
            st.session_state.clear(); st.session_state['qs_active']=selected; st.rerun()
        else:
            st.session_state['qs_retry']=now+2; st.error('Incorrect password.')
