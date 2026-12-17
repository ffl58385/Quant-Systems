import time
import runpy
from pathlib import Path
import streamlit as st
from auth import expected, verify, allowed
st.set_page_config(page_title='AXIOM | Quantitative Intelligence',page_icon='◈',layout='wide')
ROOT=Path(__file__).resolve().parent
st.markdown('''<style>
.stApp{background:#080d15;color:#e6edf6}.block-container{max-width:1500px;padding-top:2rem;padding-bottom:3rem}
[data-testid="stSidebar"]{border-right:1px solid #263448} [data-testid="stMetric"]{background:#111b28;border:1px solid #263448;padding:14px;border-radius:8px}
.ax-nav{font-size:24px;font-weight:750;letter-spacing:.12em;border-bottom:1px solid #263448;padding:0 0 18px}.ax-nav small{font-size:11px;color:#8da4b9;letter-spacing:.14em}.ax-hero{padding:58px 30px;background:radial-gradient(ellipse at 90% 15%,#163e3c,transparent 65%),#0e1724;border:1px solid #263448;border-radius:12px;margin:20px 0}.ax-hero h1{font-size:clamp(36px,5vw,68px);line-height:1.05;letter-spacing:-.045em;max-width:900px}.ax-hero p{color:#a9bdd0;font-size:18px;max-width:720px}.ax-kicker{color:#48d8ae;font-size:12px;letter-spacing:.16em;font-weight:700}.stButton button{border-radius:7px}.ax-foot{color:#8da4b9;border-top:1px solid #263448;margin-top:30px;padding-top:20px;font-size:13px}
</style>''',unsafe_allow_html=True)
scopes={'Market & equity research':'research','Quantitative trading':'trading'}
files={'research':'quant_terminal.py','trading':'market_maker.py'}
st.sidebar.markdown('### ◈ AXIOM')
st.sidebar.caption('UNIVERSAL ACCESS / V31.0')
if st.session_state.pop('axiom_go_customer',False): st.session_state['axiom_nav']='Customer workspace'
nav=st.sidebar.radio('Platform',['Overview',*scopes,'Account & access','Customer workspace','About AXIOM','Support AXIOM','Privacy & transparency'],key='axiom_nav')
# Stop active schedulers when navigating away; never start on login.
if nav!='Quantitative trading':
    for key in ('algo184_running','pro20_running'): st.session_state[key]=False
if st.sidebar.button('Sign out · clear session',key='axiom_logout'):
    if st.session_state.get("customer_token"):
        from customer import api
        try: api("POST","/logout")
        except Exception: st.warning("Server session could not be revoked; it will expire."); st.stop()
    st.session_state.clear(); st.rerun()
if nav in scopes and allowed(scopes[nav]):
    runpy.run_path(str(ROOT/files[scopes[nav]]),run_name='__main__'); st.stop()
st.markdown('<div class="ax-nav">◈ AXIOM <small>QUANTITATIVE INTELLIGENCE / V31.0</small></div>',unsafe_allow_html=True)
if nav=='Customer workspace':
    from customer import customer_ui
    customer_ui()
elif nav=='Overview':
    st.markdown('''<div class="ax-hero"><div class="ax-kicker">UNIVERSAL ACCESS · RESEARCH & SIMULATION</div><h1>Financial intelligence.<br>Without barriers.</h1><p>Analyze markets, develop systematic strategies, construct portfolios and evaluate risk in one quantitative workstation.</p></div>''',unsafe_allow_html=True)
    cols=st.columns(3)
    for col,(title,desc) in zip(cols,[('Markets & intelligence','Equity fundamentals, valuation, financial news and global economics.'),('Quant & strategies','Stochastic models, machine learning, backtesting and optimization.'),('Portfolio & execution','Portfolio allocation, risk analytics and simulated order management.')]):
        with col:
            with st.container(border=True): st.subheader(title); st.write(desc)
    st.subheader('Free for everyone')
    st.write('No subscriptions, premium tiers or credit card. All research tools have the same access policy.')
    st.info('Currently in controlled beta. Create a free account in Customer workspace. Research access opens after operator approval of data rights and security.')
    if st.button('Create free account'):
        st.session_state['axiom_go_customer']=True; st.rerun()
elif nav=='About AXIOM':
    st.title('About AXIOM'); st.write('Our mission is to make quantitative financial research accessible regardless of financial resources.')
    st.write('An independent founder-led project originating in Omaha, Nebraska. Company formation and brand clearance are pending.')
    st.subheader('Our founder'); st.write('A finance and economics student developing accessible research and simulation tools.')
elif nav=='Support AXIOM':
    st.title('Support free financial research'); st.write('Voluntary contributions, research partnerships and sponsorships may help fund infrastructure. Support never changes feature access.')
    st.info('No donations are being collected yet. Use customer feedback to express interest in supporting the project.')
elif nav=='Privacy & transparency':
    st.title('Privacy & transparency'); st.write('Accounts store email, salted password hashes, session token hashes, preferences, watchlists and feedback. Account export and deletion are available in Customer workspace.')
    st.write('Trading records are session-based; exported files and backups are not erased by account deletion. Data providers may receive market-data requests. No payment collection or real-money execution.')
    st.warning('Draft transparency notice, not a finalized privacy policy. Public launch requires licensing, security and legal review.')
else:
    st.title('Account & access' if nav=='Account & access' else nav)
    for label,scope in scopes.items():
        if nav!='Account & access' and scope!=scopes[nav]: continue
        with st.container(border=True):
            st.subheader(label)
            if allowed(scope): st.success('Unlocked for this session'); continue
            secret=expected(scope)
            if secret is None: st.warning('Access not configured. Contact the administrator.'); continue
            with st.form('axiom_login_'+scope,clear_on_submit=True):
                password=st.text_input('Workspace password',type='password'); submit=st.form_submit_button('Unlock workspace')
            if submit:
                now=time.monotonic()
                if now<st.session_state.get('axiom_retry',0): st.error('Wait before retrying.')
                elif verify(password,secret):
                    st.session_state['axiom_access']=list(set(st.session_state.get('axiom_access',[]))|{scope}); st.rerun()
                else: st.session_state['axiom_retry']=now+2; st.error('Incorrect password.')
    st.caption('Legacy administrator access during beta. Sign out clears session data; download trading backups first.')
st.markdown('<div class="ax-foot">AXIOM · Independent research prototype · No real-money execution. Data may be delayed. Not investment advice. Commercial data rights and production security have not been validated.</div>',unsafe_allow_html=True)
