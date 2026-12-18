"""Streamlit smoke tests. No external quotes or saved secrets needed."""
import secrets
from streamlit.testing.v1 import AppTest


def go(at,key):
    at.selectbox(key='v37_selection').select(key).run()
    assert not at.exception,at.exception
    return at


def test_navigation_and_gate():
    at=AppTest.from_file('app.py',default_timeout=45)
    code=secrets.token_urlsafe(16)
    at.secrets['MARKET_MAKER_PASSWORD']=code
    at.secrets['TERMINAL_PASSWORD']=secrets.token_urlsafe(16)
    at.run()
    assert not at.exception and not at.error
    assert at.title[0].value=='Market maker'
    assert at.selectbox(key='m_symbol').value=='USD/JPY'
    assert 'Event CSV' not in at.selectbox(key='m_scenario').options
    at.selectbox(key='m_scenario').select('Feed outage').run()
    assert 'Stale feed' in at.session_state['maker_result'][0].status.values
    go(at,'Trading / Market maker')
    password=next(t for t in at.text_input if t.label=='Workspace password')
    password.input(code)
    next(b for b in at.button if b.label=='Unlock').click().run()
    assert not at.exception
    assert at.session_state['axiom_access']==['trading']
    assert 'Event CSV' in at.selectbox(key='m_scenario').options
    go(at,'Trading / Order book & liquidity')
    assert not at.error
    go(at,'Trading / Advanced order management system')
    next(b for b in at.button if b.label=='Create OMS account').click().run()
    assert not at.exception and not at.error
    go(at,'Research / Research dashboard')
    assert any(t.label=='Workspace password' for t in at.text_input)
    go(at,'Market dashboard')
    assert not at.error
    next(b for b in at.button if b.label=='Sign out / clear session').click().run()
    assert 'axiom_access' not in at.session_state


def test_comparison():
    at=AppTest.from_file('app.py',default_timeout=45).run()
    at.button(key='go_Strategy lab').click().run()
    next(b for b in at.button if b.label=='Run comparison').click().run()
    assert not at.exception and not at.error
    assert len(at.session_state['lab_result'][-1]['scores'])==9
