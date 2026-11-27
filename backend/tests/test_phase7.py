import pytest
from fastapi.testclient import TestClient
from backend.app.main import app,limits
from backend.app.accounts import Accounts
from cryptography.fernet import Fernet

@pytest.fixture
def clients(tmp_path,monkeypatch):
    for k in ('DATABASE_URL','REDIS_URL','PUBLIC_ORIGIN','ADMIN_TOKEN'):monkeypatch.delenv(k,raising=False)
    monkeypatch.setenv('DATA_DIR',str(tmp_path));monkeypatch.setenv('ENABLE_ACCOUNTS','true');monkeypatch.setenv('PUBLIC_DEPLOYMENT','false');monkeypatch.setenv('ENABLE_PUBLIC_DATA','false');monkeypatch.setenv('OPENAI_API_KEY','operator-only'); limits.clear()
    store=Accounts(tmp_path);store.create('a@example.com','password-A-123');store.create('b@example.com','password-B-123')
    with TestClient(app) as c:
        yield c,store

def login(c,email,password):
    r=c.post('/api/auth/login',json={'email':email,'password':password},headers={'origin':'http://testserver'});assert r.status_code==200,r.text;assert 'HttpOnly' in r.headers['set-cookie'];return c.cookies.get('mc_session')

def test_anonymous_block(clients):
    c,_=clients;assert c.get('/',follow_redirects=False).status_code==303;assert c.get('/api/portfolio/ledger/paper').status_code==401;assert c.get('/api/settings').status_code==401;assert c.get('/api/auth/me').json()['authenticated'] is False

def test_account_isolation(clients):
    c,store=clients;a=login(c,'a@example.com','password-A-123');h={'origin':'http://testserver'}
    assert c.get('/api/auth/me').json()['email']=='a@example.com'
    assert c.put('/api/portfolio/watch',json={'symbol':'INFY.NS','note':'only A'},headers=h).status_code==200
    assert c.put('/api/settings/openai',json={'values':{'OPENAI_API_KEY':'private-a'}},headers=h).status_code==200
    assert 'only A' in c.get('/api/portfolio/watch').text
    c.cookies.clear();login(c,'b@example.com','password-B-123');assert 'only A' not in c.get('/api/portfolio/watch').text
    providers=c.get('/api/settings').json()['providers'];assert not next(x for x in providers if x['id']=='openai')['fields'][0]['configured']
    assert c.get('/api/portfolio/ledger/paper').status_code==200
    c.cookies.clear();c.cookies.set('mc_session',a);assert 'only A' in c.get('/api/portfolio/watch').text

def test_csrf_logout(clients):
    c,store=clients;t=login(c,'a@example.com','password-A-123');assert c.post('/api/auth/logout',headers={'origin':'https://evil.example'}).status_code==403;assert store.lookup(t)
    assert c.post('/api/auth/logout',headers={'origin':'http://testserver'}).status_code==200;assert not store.lookup(t);assert c.get('/api/portfolio/watch').status_code==401

def test_invalid_password(clients):
    c,_=clients;assert c.post('/api/auth/login',headers={'origin':'http://testserver'},json={'email':'a@example.com','password':'wrong'}).status_code==401

def test_sessions_hashed(clients):
    c,store=clients;t=login(c,'a@example.com','password-A-123');assert t.encode() not in store.db.read_bytes();assert b'password-A-123' not in store.db.read_bytes()

def test_public_startup_requires_auth(tmp_path,monkeypatch):
    monkeypatch.setenv('PUBLIC_DEPLOYMENT','true');monkeypatch.setenv('ENABLE_ACCOUNTS','false');monkeypatch.setenv('DATA_DIR',str(tmp_path));
    with pytest.raises(RuntimeError):
        with TestClient(app):pass

def test_drift_known_distribution():
    import numpy as np,pandas as pd
    from ml.maintenance import psi,drift
    a=np.linspace(-1,1,252);assert psi(a,a)==0;assert psi(a,a+5)>.25;assert psi(a,a[:5]) is None
    assert drift(pd.DataFrame({'r':a}),pd.DataFrame({'r':a+5}))['status']=='drift_detected'

def test_paper_account_isolation(clients):
    c,_=clients;login(c,'a@example.com','password-A-123');h={'origin':'http://testserver'}
    r=c.post('/api/portfolio/ledger/paper',headers=h,json={'symbol':'INFY.NS','side':'BUY','quantity':10,'price':100,'date':'2026-01-02','request_id':'request-123456'});assert r.status_code==200,r.text
    assert 'INFY.NS' in c.get('/api/portfolio/ledger/paper').text
    c.cookies.clear();login(c,'b@example.com','password-B-123');assert 'INFY.NS' not in c.get('/api/portfolio/ledger/paper').text

def test_ws_requires_session(clients):
    from starlette.websockets import WebSocketDisconnect
    c,_=clients
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect('/ws/market'):pass
    login(c,'a@example.com','password-A-123')
    with c.websocket_connect('/ws/market') as ws:assert ws.receive_json()['mode']=='demo'

def test_preferences_isolated(clients):
    c,store=clients;login(c,'a@example.com','password-A-123');assert c.get('/api/auth/preferences').json()=={'news':False,'prices':False,'external':False};h={'origin':'http://testserver'}
    assert c.put('/api/auth/preferences',headers=h,json={'news':True,'prices':False,'external':True}).status_code==200
    assert len(store.opted())==1;assert c.get('/api/auth/preferences').json()['external']
    c.cookies.clear();login(c,'b@example.com','password-B-123');assert not c.get('/api/auth/preferences').json()['external']

def test_secrets_not_echoed(clients):
    c,_=clients;r=c.post('/api/auth/login',headers={'origin':'http://testserver'},json={'email':'x','password':'sensitive-'+('x'*150)});assert r.status_code==422;assert 'sensitive-' not in r.text

def test_private_plan_history_and_drift(clients,tmp_path):
    import json
    c,store=clients;token=login(c,'a@example.com','password-A-123');uid=store.lookup(token)[0];path=tmp_path/'users'/uid/'plans';path.mkdir(parents=True);(path/'INFY.NS_2026-11-26.json').write_text(json.dumps({'symbol':'INFY.NS','decision':'2026-11-26','valid_until':'2026-11-27T09:15:00+05:30','probability_up':.8,'model_version':'fixture-version'}))
    assert 'fixture-version' in c.get('/api/advisor').text
    c.cookies.clear();login(c,'b@example.com','password-B-123');assert 'fixture-version' not in c.get('/api/advisor').text
    assert c.get('/api/performance/drift').json()['status']=='not_checked'

def test_public_cookie(tmp_path,monkeypatch):
    monkeypatch.setenv('PUBLIC_DEPLOYMENT','true');monkeypatch.setenv('ENABLE_ACCOUNTS','true');monkeypatch.setenv('PUBLIC_ORIGIN','https://compass.example');monkeypatch.setenv('VAULT_KEY',Fernet.generate_key().decode());monkeypatch.setenv('DATA_DIR',str(tmp_path));monkeypatch.delenv('DATABASE_URL',raising=False);monkeypatch.delenv('REDIS_URL',raising=False)
    Accounts(tmp_path).create('secure@example.com','secure-password-123')
    with TestClient(app,base_url='https://compass.example') as c:
        r=c.post('/api/auth/login',headers={'origin':'https://compass.example'},json={'email':'secure@example.com','password':'secure-password-123'});assert r.status_code==200;assert 'Secure' in r.headers['set-cookie'];assert 'SameSite=strict' in r.headers['set-cookie'];assert r.headers['strict-transport-security'];assert c.get('/api/ready').json()['status']=='ready'
