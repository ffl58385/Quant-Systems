import os, requests, streamlit as st

def api(method,path,body=None):
    url=os.getenv('AXIOM_API_URL','http://127.0.0.1:8000').rstrip('/')
    token=st.session_state.get('customer_token','')
    r=requests.request(method,url+path,json=body,headers={'Authorization':'Bearer '+token} if token else {},timeout=8)
    if not r.ok: raise ValueError('Request rejected ('+str(r.status_code)+')')
    return r.json()
def customer_ui():
    st.title('Customer workspace · Private beta')
    st.caption('Individual accounts, saved watchlists and beta feedback. No billing or live trading.')
    try:
        if not st.session_state.get('customer_token'):
            with st.form('customer_login',clear_on_submit=True):
                email=st.text_input('Email'); password=st.text_input('Password (12+ characters)',type='password'); invite=st.text_input('Invitation code (registration only)',type='password'); a=st.form_submit_button('Sign in'); b=st.form_submit_button('Create account')
            if b: api('POST','/register',dict(email=email,password=password,invite=invite)); st.success('Account created. Sign in.')
            if a: st.session_state['customer_token']=api('POST','/login',dict(email=email,password=password))['token']; st.rerun()
            return
        u=api('GET','/me'); st.write(u['email']); st.caption('Beta access · Billing disabled')
        if st.button('Sign out of customer account'): api('POST','/logout'); st.session_state.pop('customer_token',None); st.rerun()
        with st.form('watchlist'):
            symbols=st.text_area('Saved symbols, comma separated',','.join(api('GET','/watchlist')['symbols'])); save=st.form_submit_button('Save watchlist')
        if save: api('PUT','/watchlist',{'symbols':[s.strip() for s in symbols.split(',') if s.strip()]}); st.success('Saved')
        with st.form('feedback',clear_on_submit=True):
            message=st.text_area('Beta feedback',max_chars=2000); send=st.form_submit_button('Send feedback')
        if send: api('POST','/feedback',{'message':message}); st.success('Feedback received')
    except (requests.RequestException,ValueError):
        st.warning('Customer service unavailable or request rejected. Check credentials or API configuration.')
        if st.button('Clear customer session'): st.session_state.pop('customer_token',None); st.rerun()
