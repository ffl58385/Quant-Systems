import os, json, requests, streamlit as st

def api(method,path,body=None):
    url=os.getenv('AXIOM_API_URL','http://127.0.0.1:8000').rstrip('/')
    token=st.session_state.get('customer_token','')
    r=requests.request(method,url+path,json=body,headers={'Authorization':'Bearer '+token} if token else {},timeout=8)
    if not r.ok: raise ValueError('Request rejected ('+str(r.status_code)+')')
    return r.json()
def customer_ui():
    st.title('Free account · Universal access')
    st.caption('Free individual accounts, saved watchlists and beta feedback. No billing or live trading.')
    try:
        if not st.session_state.get('customer_token'):
            with st.form('customer_login',clear_on_submit=True):
                email=st.text_input('Email'); password=st.text_input('Password (12+ characters)',type='password'); invite=st.text_input('Invitation code (if beta requires one)',type='password'); a=st.form_submit_button('Sign in'); b=st.form_submit_button('Create account')
            if b: api('POST','/register',dict(email=email,password=password,invite=invite)); st.success('Account created. Sign in.')
            if a: st.session_state['customer_token']=api('POST','/login',dict(email=email,password=password))['token']; st.rerun()
            return
        u=api('GET','/me'); st.write(u['email']); st.caption('Universal access · Always free')
        if st.button('Sign out of customer account'): api('POST','/logout'); st.session_state.pop('customer_token',None); st.rerun()
        prefs=api('GET','/preferences')
        with st.form('preferences'):
            name=st.text_input('Display name',prefs['display_name'],max_chars=80)
            interest=st.text_input('Research interests',prefs['research_interest'],max_chars=200)
            if st.form_submit_button('Save preferences'):
                api('PUT','/preferences',{'display_name':name,'research_interest':interest}); st.success('Saved')
        if st.button('Prepare account data export'):
            st.download_button('Download account data',json.dumps(api('GET','/account/export'),indent=2),'axiom-account.json','application/json')
        with st.expander('Delete customer account'):
            confirm=st.checkbox('Permanently delete my customer account and saved data')
            if st.button('Delete account',disabled=not confirm):
                api('DELETE','/account'); st.session_state.clear(); st.rerun()
        with st.form('watchlist'):
            symbols=st.text_area('Saved symbols, comma separated',','.join(api('GET','/watchlist')['symbols'])); save=st.form_submit_button('Save watchlist')
        if save: api('PUT','/watchlist',{'symbols':[s.strip() for s in symbols.split(',') if s.strip()]}); st.success('Saved')
        with st.form('feedback',clear_on_submit=True):
            message=st.text_area('Beta feedback',max_chars=2000); send=st.form_submit_button('Send feedback')
        if send: api('POST','/feedback',{'message':message}); st.success('Feedback received')
    except (requests.RequestException,ValueError):
        st.warning('Customer service unavailable or request rejected. Check credentials or API configuration.')
        if st.button('Clear customer session'): st.session_state.pop('customer_token',None); st.rerun()
