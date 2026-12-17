import os,tempfile
from pathlib import Path
_tmp=tempfile.TemporaryDirectory()
os.environ['DATABASE_URL']='sqlite:///'+str(Path(_tmp.name)/'test.db')
os.environ['BETA_INVITE']='test-invite'
from service import app
from fastapi.testclient import TestClient

def test_isolation():
    with TestClient(app) as c:
        def register(email):
            x={'email':email,'password':'long-test-password'}
            assert c.post('/register',json={**x,'invite':'wrong'}).status_code==403
            assert c.post('/register',json={**x,'invite':'test-invite'}).status_code==201
            assert c.post('/register',json={**x,'invite':'test-invite'}).status_code==409
            assert c.post('/login',json={**x,'password':'incorrect-password'}).status_code==401
            return {'Authorization':'Bearer '+c.post('/login',json=x).json()['token']}
        a=register('a@example.com'); b=register('b@example.com')
        assert c.get('/watchlist').status_code==401
        assert c.put('/watchlist',headers=a,json={'symbols':['SPY','QQQ']}).status_code==200
        assert c.get('/watchlist',headers=b).json()=={'symbols':[]}
        assert c.get('/watchlist',headers=a).json()=={'symbols':['SPY','QQQ']}
        assert c.post('/feedback',headers=a,json={'message':'test'}).status_code==200
        assert c.post('/logout',headers=a).status_code==200
        assert c.get('/me',headers=a).status_code==401
