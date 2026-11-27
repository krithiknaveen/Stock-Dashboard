from datetime import datetime,timedelta,timezone
import pytest
from fastapi.testclient import TestClient
from backend.app.portfolio import Portfolio, quote_marks, xirr, parse_csv, fees
from backend.app.intelligence import Store
from backend.app.main import app
NOW=datetime(2026,11,27,9,tzinfo=timezone.utc)
def row(side='BUY',qty=10,price=100,fee=10,day='2025-11-27',key='example-request',symbol='INFY.NS'):
    return dict(symbol=symbol,side=side,quantity=qty,price=price,fee=fee,date=day,request_id=key)
def marks(price=120,now=NOW,quality='provider',source='fixture'):
    return quote_marks({'quotes':[dict(symbol='INFY.NS',group='Stocks',unit='INR',quality=quality,source=source,asof=now.isoformat(),session_date=now.date().isoformat(),price=price)]},NOW)
def test_fifo_and_partial_sale(tmp_path):
    p=Portfolio(tmp_path);p.add([row(),row(qty=10,price=200,key='second-req'),row('SELL',15,250,20,'2026-01-01','third-req')],'real',NOW);s=p.summary('real',marks(),NOW)
    assert s['holdings'][0]['quantity']==5 and s['cost_basis']==1005 and s['realized']==1715 and s['unrealized']==-405
    assert s['xirr'] is not None
    assert Portfolio(tmp_path).summary('real',{},NOW)['realized']==1715

def test_cashflow_and_xirr():
    assert xirr([('2025-11-27',-100),('2026-11-27',110)])==pytest.approx(.1)
    assert xirr([('2025-01-01',-100),('2025-02-01',50),('2025-03-01',-20),('2026-01-01',100)]) is None
    assert xirr([('2026-11-01',-100),('2026-11-02',110)]) is None

def test_atomic_import_and_idempotency(tmp_path):
    p=Portfolio(tmp_path);raw='date,symbol,side,quantity,price,fee\n2025-11-27,INFY.NS,BUY,10,100,0\n';a=p.add(parse_csv(raw),'real',NOW);assert p.add(parse_csv(raw),'real',NOW)==a
    with pytest.raises(ValueError):p.add([row(key='new-buy'),row('SELL',999,key='bad-sale')],'real',NOW)
    assert p.summary('real',{},NOW)['transaction_count']==1
    with pytest.raises(ValueError):p.add([row(qty=1.5)],'real',NOW)
    with pytest.raises(ValueError):p.add([row(price=float('nan'))],'real',NOW)
    with pytest.raises(ValueError):parse_csv('date,symbol,side,quantity,price,fee\n2025-11-27,INFY.NS,BUY,10,100,0,extra\n')

def test_missing_demo_stale_marks(tmp_path):
    p=Portfolio(tmp_path);p.add([row()],'real',NOW);assert marks(quality='demo')=={};assert marks(now=NOW-timedelta(minutes=21))=={};assert marks(now=NOW+timedelta(seconds=1))=={}
    s=p.summary('real',{},NOW);assert s['value'] is None and s['unrealized'] is None and s['xirr'] is None and s['sector_weights']=={}
    assert not marks(quality='daily')['INFY.NS']['alertable']

def test_paper_cash_and_marks(tmp_path):
    p=Portfolio(tmp_path);assert p.summary('paper',{},NOW)['cash']==1000000
    p.add([row(qty=100)],'paper',NOW);s=p.summary('paper',marks(),NOW);assert s['equity'] is None and s['cash']<990000 and s['transactions'][0]['price']==100.05 and s['transactions'][0]['fee']==fees(1000500,True)/100
    p.paper_mark('INFY.NS',120,NOW);s=p.summary('paper',{},NOW);assert s['equity']==pytest.approx(s['cash']+12000) and s['holdings'][0]['mark']['quality']=='fictional'
    assert p.summary('paper',{},NOW+timedelta(days=2))['equity'] is None
    with pytest.raises(ValueError):p.add([row(qty=1000000,key='too-big')],'paper',NOW)
    with pytest.raises(ValueError):p.add([row('SELL',101,key='oversell')],'paper',NOW)
    p.add([row('SELL',100,120,key='sell-all')],'paper',NOW);s=p.summary('paper',{},NOW);assert s['cash']==s['equity'] and s['cash']-1000000==pytest.approx(s['realized']);assert p.summary('real',{},NOW)['transaction_count']==0

def test_alert_crossing_dedup_and_daily_rejection(tmp_path):
    p=Portfolio(tmp_path);s=Store(tmp_path);p.alert('INFY.NS','above',110);p.check_alerts(marks(100,NOW-timedelta(minutes=2)),s,NOW);p.check_alerts(marks(120,quality='daily'),s,NOW);assert not s.notices()
    p.check_alerts(marks(120,NOW-timedelta(minutes=1)),s,NOW);assert len(s.notices())==1 and p.alerts()[0]['state']=='fired';p.check_alerts(marks(125),s,NOW);assert len(s.notices())==1

def test_alert_source_change_and_cancel(tmp_path):
    p=Portfolio(tmp_path);s=Store(tmp_path);a=p.alert('INFY.NS','below',110);p.check_alerts(marks(120,NOW-timedelta(minutes=2)),s,NOW);p.check_alerts(marks(100,NOW-timedelta(minutes=1),source='different'),s,NOW);assert not s.notices();p.cancel(a);assert p.alerts()[0]['state']=='cancelled'

def test_portfolio_api_auth_journal_quiz(tmp_path,monkeypatch):
    monkeypatch.setenv('DATA_DIR',str(tmp_path));monkeypatch.setenv('ADMIN_TOKEN','secret');monkeypatch.setenv('ENABLE_PUBLIC_DATA','false');monkeypatch.setenv('ENABLE_NEWS_SCHEDULER','false');monkeypatch.setenv('ENABLE_PRICE_ALERT_SCHEDULER','false')
    with TestClient(app) as c:
        h={'X-Admin-Token':'secret'};assert c.get('/api/portfolio/ledger/paper').status_code==401
        assert c.get('/api/portfolio/ledger/paper',headers=h).json()['cash']==1000000
        r=c.post('/api/portfolio/ledger/paper',headers=h,json=row());assert r.status_code==200,r.text;id=r.json()['ids'][0]
        assert c.post('/api/portfolio/journal',headers=h,json={'trade_id':id,'note':'Fixture reflection'}).status_code==200
        assert len(c.get('/api/portfolio/journal',headers=h).json()['notes'])==1
        assert c.put('/api/portfolio/watch',headers=h,json={'symbol':'INFY.NS','note':'fixture'}).status_code==200
        assert c.get('/api/portfolio/watch',headers=h).json()['watch'][0]['mark'] is None
        d=c.get('/api/portfolio/learn',headers=h).json();assert len(d['lessons'])==12 and 'answer' not in d['lessons'][0]
        assert not c.post('/api/portfolio/learn/shares',headers=h,json={'answer':0}).json()['correct'];assert c.post('/api/portfolio/learn/shares',headers=h,json={'answer':1}).json()['correct'];assert 'shares' in c.get('/api/portfolio/learn',headers=h).json()['completed']
        assert c.get('/api/health').json()['phase']>=6 and 'Paper trading' in c.get('/').text

def test_allocation_and_remove(tmp_path):
    p=Portfolio(tmp_path);ids=p.add([row()], 'real',NOW);s=p.summary('real',marks(),NOW);assert s['sector_weights']=={'IT':1.0} and s['effective_stocks']==1 and s['warnings'];p.remove_last_real(ids[0]);assert p.summary('real',{},NOW)['transaction_count']==0

def test_provider_paper_fill_gate(tmp_path,monkeypatch):
    from backend.app import portfolio_routes as routes
    monkeypatch.setenv('DATA_DIR',str(tmp_path));monkeypatch.setenv('ADMIN_TOKEN','secret');monkeypatch.setattr(routes,'session',lambda now:{'state':'Scheduled open'})
    async def good(request):
        now=datetime.now(timezone.utc);return {'INFY.NS':{'price':15000,'source':'mock broker','quality':'provider','alertable':True,'observed':now.isoformat()}}
    async def empty(request):return {}
    h={'X-Admin-Token':'secret'};r={**row(),'price_mode':'provider'}
    with TestClient(app) as c:
        monkeypatch.setattr(routes,'marks',empty);assert c.post('/api/portfolio/ledger/paper',headers=h,json=r).status_code==422
        monkeypatch.setattr(routes,'marks',good);assert c.post('/api/portfolio/ledger/real',headers=h,json=r).status_code==422
        assert c.post('/api/portfolio/ledger/paper',headers=h,json=r).status_code==200
        trade=c.get('/api/portfolio/ledger/paper',headers=h).json()['transactions'][0];assert trade['price']==150.08 and 'mock broker' in trade['source']

def test_paper_concurrent_cash_serialized(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    p=Portfolio(tmp_path)
    def buy(i):
        try:p.add([row(qty=7000,key='parallel-'+str(i))],'paper',NOW);return True
        except ValueError:return False
    with ThreadPoolExecutor(max_workers=2) as pool: result=list(pool.map(buy,[1,2]))
    assert sum(result)==1 and p.summary('paper',{},NOW)['cash']>=0
