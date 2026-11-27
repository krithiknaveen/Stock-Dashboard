from datetime import datetime
from zoneinfo import ZoneInfo
import pytest,httpx
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.calendar import session
from backend.app.providers import demo,quote,stamp,broker
from backend.app.catalog import CAT
from backend.app.settings import Vault
@pytest.fixture
def client(tmp_path,monkeypatch):
 monkeypatch.setenv('DATA_DIR',str(tmp_path)); monkeypatch.setenv('ENABLE_PUBLIC_DATA','false'); monkeypatch.delenv('ADMIN_TOKEN',raising=False); monkeypatch.setenv('PUBLIC_DEPLOYMENT','false')
 for k in ['KITE_API_KEY','KITE_ACCESS_TOKEN','UPSTOX_ACCESS_TOKEN','TWELVE_DATA_API_KEY']: monkeypatch.delenv(k,raising=False)
 with TestClient(app) as c: yield c

def test_overview(client):
 d=client.get('/api/overview').json(); assert d['mode']=='demo'; assert len(d['quotes'])==len(CAT); assert all(q['quality']=='demo' and q['asof'] is None for q in d['quotes']); b=d['breadth']; assert b['up']+b['down']+b['flat']==b['count']; assert client.get('/api/overview').json()==d

def test_calendar():
 t=lambda d:datetime.fromisoformat(d).replace(tzinfo=ZoneInfo('Asia/Kolkata'))
 assert session(t('2026-11-27T09:15:00'))['state']=='Scheduled open';assert session(t('2026-11-27T15:30:00'))['state']=='Scheduled closed';assert session(t('2026-11-24T11:00:00'))['state']=='Holiday';assert session(t('2027-01-04T12:00:00'))['state']=='Calendar unverified'

def test_quote_validation():
 assert quote('NIFTY',float('nan'),10,'x','provider') is None;assert quote('NIFTY',110,100,'x','provider')['change_pct']==10;assert stamp('bad') is None;assert demo('NIFTY')['history'][-1]==demo('NIFTY')['price']

def test_settings_secret(client,tmp_path):
 r=client.put('/api/settings/openai',json={'values':{'OPENAI_API_KEY':'top-secret-123'}});assert r.status_code==200;assert 'top-secret-123' not in client.get('/api/settings').text;assert b'top-secret-123' not in (tmp_path/'settings.sqlite3').read_bytes();assert client.put('/api/settings/openai',json={'values':{'UNKNOWN':'x'}}).status_code==422

def test_settings_admin(client,monkeypatch):
 monkeypatch.setenv('ADMIN_TOKEN','abc');assert client.get('/api/settings').status_code==401;assert client.get('/api/settings',headers={'X-Admin-Token':'abc'}).status_code==200;assert client.put('/api/settings/openai',headers={'X-Admin-Token':'abc','Origin':'https://evil.example'},json={'values':{'OPENAI_API_KEY':'x'}}).status_code==403

def test_provider_states(client):
 assert client.post('/api/settings/dhan/test').json()['status']=='unsupported';assert client.post('/api/settings/upstox/test').json()['status']=='missing'

def test_socket(client):
 with client.websocket_connect('/ws/market') as w: assert w.receive_json()['mode']=='demo'

def test_broker_parser(tmp_path):
 import asyncio
 v=Vault(tmp_path);v.save({'KITE_API_KEY':'key','KITE_ACCESS_TOKEN':'token'})
 def handler(req):
  assert req.headers['Authorization']=='token key:token';return httpx.Response(200,json={'data':{'NSE:NIFTY 50':{'last_price':110,'ohlc':{'close':100},'timestamp':'2026-11-27 10:00:00'}}})
 async def run():
  async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c: return await broker(c,v,'zerodha')
 out=asyncio.run(run()); assert out['NIFTY']['change_pct']==10;assert out['NIFTY']['quality']=='provider';assert out['NIFTY']['asof'] is not None

def test_ui(client):
 assert 'Market overview' in client.get('/').text;assert client.get('/app.js').status_code==200;assert client.get('/styles.css').status_code==200
