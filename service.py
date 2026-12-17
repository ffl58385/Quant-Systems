"""Local beta account API. No payment or market-data redistribution."""
import os, hashlib, secrets, hmac, time, re, json
from contextlib import contextmanager
from sqlalchemy import create_engine, text
from fastapi import FastAPI, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field

engine=create_engine(os.getenv('DATABASE_URL','sqlite:///axiom.db'),pool_pre_ping=True)
app=FastAPI(title='AXIOM V31 universal access API')
bearer=HTTPBearer(auto_error=False)

def init():
    with engine.begin() as c:
        for sql in ["CREATE TABLE IF NOT EXISTS users (id VARCHAR(64) PRIMARY KEY,email VARCHAR(254) UNIQUE NOT NULL, salt VARCHAR(64) NOT NULL, digest VARCHAR(128) NOT NULL)","CREATE TABLE IF NOT EXISTS sessions (token VARCHAR(64) PRIMARY KEY, uid VARCHAR(64) NOT NULL REFERENCES users(id), expires BIGINT NOT NULL)","CREATE TABLE IF NOT EXISTS watchlists (uid VARCHAR(64) PRIMARY KEY REFERENCES users(id), symbols TEXT NOT NULL)","CREATE TABLE IF NOT EXISTS feedback (id VARCHAR(64) PRIMARY KEY,uid VARCHAR(64) NOT NULL REFERENCES users(id),message TEXT NOT NULL)"]:
            c.execute(text(sql))
        c.execute(text("CREATE TABLE IF NOT EXISTS beta_settings (uid VARCHAR(64) PRIMARY KEY REFERENCES users(id), settings TEXT NOT NULL)"))
@app.on_event('startup')
def startup(): init()
def digest(password,salt): return hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex()
def tokenhash(t): return hashlib.sha256(t.encode()).hexdigest()
class Credentials(BaseModel):
    email:str=Field(max_length=254)
    password:str=Field(min_length=12,max_length=128)
class Registration(Credentials):
    invite:str=Field(default="",max_length=256)
class Watchlist(BaseModel):
    symbols:list[str]=Field(max_length=50)
class Feedback(BaseModel):
    message:str=Field(min_length=1,max_length=2000)
def current(auth:HTTPAuthorizationCredentials=Depends(bearer)):
    if not auth: raise HTTPException(401,'Sign in required')
    with engine.connect() as c:
        row=c.execute(text('SELECT u.id,u.email FROM sessions s JOIN users u ON u.id=s.uid WHERE s.token=:t AND s.expires>:now'),dict(t=tokenhash(auth.credentials),now=int(time.time()))).mappings().first()
    if not row: raise HTTPException(401,'Session expired')
    return dict(row)
@app.get('/health')
def health(): return {'status':'ok','version':'31.0','mode':'private beta'}
@app.post('/register',status_code=201)
def register(x:Registration):
    invite=os.getenv('BETA_INVITE','')
    if os.getenv('AXIOM_OPEN_REGISTRATION','0') != '1' and (not invite or not hmac.compare_digest(invite.encode(),x.invite.encode())): raise HTTPException(403,'Invitation required')
    email=x.email.strip().lower()
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email): raise HTTPException(400,'Invalid email')
    salt=secrets.token_hex(16)
    from sqlalchemy.exc import IntegrityError
    try:
        with engine.begin() as c: c.execute(text('INSERT INTO users VALUES (:id,:email,:salt,:digest)'),dict(id=secrets.token_hex(16),email=email,salt=salt,digest=digest(x.password,salt)))
    except IntegrityError: raise HTTPException(409,'Account already exists')
    return {'registered':True}
@app.post('/login')
def login(x:Credentials):
    with engine.begin() as c:
        row=c.execute(text('SELECT * FROM users WHERE email=:email'),dict(email=x.email.strip().lower())).mappings().first()
        candidate=digest(x.password,row['salt'] if row else '00'*16)
        if not row or not hmac.compare_digest(candidate,row['digest']): raise HTTPException(401,'Invalid credentials')
        t=secrets.token_urlsafe(32)
        c.execute(text('DELETE FROM sessions WHERE expires<=:now'),dict(now=int(time.time())))
        c.execute(text('INSERT INTO sessions VALUES (:t,:uid,:expires)'),dict(t=tokenhash(t),uid=row['id'],expires=int(time.time())+3600))
    return {'token':t,'expires_in':3600}
@app.post('/logout')
def logout(auth:HTTPAuthorizationCredentials=Depends(bearer)):
    if auth:
        with engine.begin() as c: c.execute(text('DELETE FROM sessions WHERE token=:t'),dict(t=tokenhash(auth.credentials)))
    return {'ok':True}
@app.get('/me')
def me(u=Depends(current)): return {**u,'plan':'Universal access','billing_enabled':False}
@app.get('/watchlist')
def watchlist(u=Depends(current)):
    with engine.connect() as c: row=c.execute(text('SELECT symbols FROM watchlists WHERE uid=:uid'),dict(uid=u['id'])).scalar()
    return {'symbols':json.loads(row) if row else []}
@app.put('/watchlist')
def save(x:Watchlist,u=Depends(current)):
    symbols=list(dict.fromkeys(s.strip().upper() for s in x.symbols))
    if any(not re.fullmatch(r'[A-Z0-9^.=/-]{1,20}',s) for s in symbols): raise HTTPException(400,'Invalid symbol')
    with engine.begin() as c: c.execute(text('INSERT INTO watchlists VALUES (:uid,:symbols) ON CONFLICT(uid) DO UPDATE SET symbols=excluded.symbols'),dict(uid=u['id'],symbols=json.dumps(symbols)))
    return {'symbols':symbols}
@app.post('/feedback')
def feedback(x:Feedback,u=Depends(current)):
    with engine.begin() as c: c.execute(text('INSERT INTO feedback VALUES (:id,:uid,:message)'),dict(id=secrets.token_hex(16),uid=u['id'],message=x.message))
    return {'received':True}

class Preferences(BaseModel):
    display_name:str=Field(default='',max_length=80)
    research_interest:str=Field(default='',max_length=200)
@app.get('/preferences')
def preferences(u=Depends(current)):
    with engine.connect() as c:
        row=c.execute(text('SELECT settings FROM beta_settings WHERE uid=:uid'),dict(uid=u['id'])).scalar()
    return json.loads(row) if row else {'display_name':'','research_interest':''}
@app.put('/preferences')
def set_preferences(x:Preferences,u=Depends(current)):
    with engine.begin() as c:
        c.execute(text('INSERT INTO beta_settings VALUES (:uid,:settings) ON CONFLICT(uid) DO UPDATE SET settings=excluded.settings'),dict(uid=u['id'],settings=json.dumps(x.model_dump())))
    return x.model_dump()
@app.get('/account/export')
def export_account(u=Depends(current)):
    with engine.connect() as c:
        messages=c.execute(text('SELECT message FROM feedback WHERE uid=:uid'),dict(uid=u['id'])).scalars().all()
    return {'email':u['email'],'watchlist':watchlist(u),'preferences':preferences(u),'feedback':messages}
@app.delete('/account')
def delete_account(u=Depends(current)):
    with engine.begin() as c:
        for table in ('sessions','watchlists','feedback','beta_settings'):
            c.execute(text(f'DELETE FROM {table} WHERE uid=:uid'),dict(uid=u['id']))
        c.execute(text('DELETE FROM users WHERE id=:uid'),dict(uid=u['id']))
    return {'deleted':True}
