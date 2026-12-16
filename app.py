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
st.markdown('''<style>
.stApp {background:#091321;color:#eef3f9;}
.block-container {max-width:1440px;padding:2.5rem 5vw 3rem;}
[data-testid="stSidebar"]{display:none;}
.qs-nav{display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #344252;padding:12px 0 24px;gap:16px;flex-wrap:wrap;}
.qs-brand{font-size:20px;font-weight:700;letter-spacing:.12em;color:#fff;}.qs-nav a{color:#b8c8db;text-decoration:none;font-size:13px;margin-left:22px;}
.qs-hero{position:relative;overflow:hidden;padding:85px 0 75px;border-bottom:1px solid #344252;background:radial-gradient(ellipse at 85% 50%,#183b55 0%,transparent 60%);}
.qs-hero svg{position:absolute;right:0;top:0;width:55%;height:100%;opacity:.45;pointer-events:none;}.qs-hero-copy{position:relative;max-width:760px;}
.qs-kicker{font-size:12px;letter-spacing:.22em;text-transform:uppercase;color:#9bb9d1;font-weight:600;}
.qs-hero h1{font-family:Georgia,serif;font-weight:400;font-size:clamp(42px,6vw,84px);line-height:1.04;letter-spacing:-.045em;color:#f5f7fa;margin:22px 0;}.qs-hero p{font-size:18px;line-height:1.7;color:#b9c9d9;max-width:570px;}
.qs-section{padding:35px 0 12px;}.qs-section h2{font-family:Georgia,serif;font-size:36px;font-weight:400;color:#f5f7fa;}
.qs-card{min-height:235px;padding:26px 12px 10px;}.qs-card h3{font-family:Georgia,serif;font-size:32px;color:#f5f7fa;font-weight:400;margin:18px 0 10px;}.qs-card p{color:#b9c9d9;line-height:1.65;}.qs-card small{color:#a9bbce;letter-spacing:.1em;}.qs-card .tag{font-size:12px;letter-spacing:.16em;font-weight:700;}
[data-testid="stVerticalBlockBorderWrapper"]{border-color:#344252!important;background:#101f30;border-radius:3px!important;}
.stButton button,.stFormSubmitButton button{background:#e5edf5;color:#102033;border:1px solid #e5edf5;border-radius:2px;font-weight:600;min-height:48px;}.stButton button:hover,.stFormSubmitButton button:hover{background:#b9d0e4;color:#091321;border-color:#b9d0e4;}
[data-testid="stForm"]{background:#101f30;padding:1.4rem;border-radius:3px;}
.qs-footer{margin-top:50px;padding:28px 0;border-top:1px solid #344252;color:#a9bbce;font-size:13px;line-height:1.8;}.qs-footer strong{color:#eef3f9;}
@media(max-width:700px){.qs-hero{padding:48px 0;}.qs-hero svg{opacity:.18;width:100%;}.qs-card{min-height:0;}.qs-nav a{margin-left:0;margin-right:15px;}}
</style>
<div class="qs-nav"><div class="qs-brand">CREIGHTON <span style="color:#8faec8">/</span> QUANT SYSTEMS</div><div><a href="#platforms">Platforms</a><a href="#research">Research</a></div></div>
<div class="qs-hero"><svg viewBox="0 0 600 360" preserveAspectRatio="xMidYMid slice" aria-hidden="true"><defs><pattern id="grid" width="36" height="36" patternUnits="userSpaceOnUse"><path d="M36 0H0V36" fill="none" stroke="#527b99" stroke-width=".6"/></pattern></defs><rect width="600" height="360" fill="url(#grid)"/><g fill="none" stroke="#8fb9d6" stroke-width="1.5"><path d="M0 290L55 260 90 280 140 210 190 235 240 155 285 190 330 110 380 145 430 65 480 100 550 35 600 50"/><path d="M0 330Q140 110 260 240T600 55" opacity=".55"/><path d="M0 310Q150 350 300 170T600 120" opacity=".4"/></g></svg><div class="qs-hero-copy"><div class="qs-kicker">Independent quantitative research</div><h1>Intelligence through<br>quantitative research.</h1><p>Exploring financial markets through rigorous analysis, statistical modeling and systematic trading research.</p><div class="qs-kicker">Research &nbsp; / &nbsp; Analytics &nbsp; / &nbsp; Simulation</div></div></div>
<div class="qs-section" id="platforms"><div class="qs-kicker">01 / Our platforms</div><h2>Two disciplines. One research environment.</h2></div>
''',unsafe_allow_html=True)
cols=st.columns(2)
for col,(name,version,accent,desc,features) in zip(cols,[('Quant Terminal','V20.2','#e4bd78','Financial intelligence for fundamental and quantitative research.','Equity research · Valuation · Econometrics · Portfolio analytics'),('Market Maker','V10.0','#69d6b0','Systematic trading research and market microstructure simulation.','Order books · Execution · Machine learning · Paper trading')]):
    with col:
        with st.container(border=True):
            st.markdown(f'<div class="qs-card" style="border-top:3px solid {accent}"><div class="tag" style="color:{accent}">PRIVATE WORKSTATION / {version}</div><h3>{name}</h3><p>{desc}</p><small>{features}</small></div>',unsafe_allow_html=True)
            if st.button('Access '+name+'  →',key='select_'+name,use_container_width=True):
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

st.markdown('''<div class="qs-section" id="research"><div class="qs-kicker">02 / Research philosophy</div><h2>Evidence before conviction.</h2><p style="color:#b9c9d9;max-width:740px;line-height:1.8">A personal research environment for studying financial markets, testing hypotheses and evaluating quantitative models. Built around transparent assumptions, reproducible analysis and disciplined risk evaluation.</p></div><div class="qs-footer"><strong>CREIGHTON / QUANT SYSTEMS</strong><br>Independent educational research project · Not affiliated with Creighton University or Citadel.<br>Research and simulation only. No investment services or real-money order execution.</div>''',unsafe_allow_html=True)
