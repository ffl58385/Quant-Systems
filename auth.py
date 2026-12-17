"""Private beta shared-secret gate. Not customer identity management."""
import hmac
import streamlit as st
KEYS={'research':'TERMINAL_PASSWORD','trading':'MARKET_MAKER_PASSWORD'}
def expected(scope):
    try:
        value=st.secrets[KEYS[scope]]
        return value if isinstance(value,str) and value else None
    except Exception:
        return None

def verify(entered, secret):
    return isinstance(entered,str) and isinstance(secret,str) and bool(secret) and hmac.compare_digest(entered.encode(),secret.encode())

def allowed(scope):
    return expected(scope) is not None and scope in st.session_state.get('axiom_access',[])

def require_access(scope):
    if not allowed(scope):
        st.error('Private beta access required. Open the main application and sign in.')
        st.stop()
