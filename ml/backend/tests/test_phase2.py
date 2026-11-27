from datetime import datetime,timedelta,timezone
import math
import pytest
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.indicators import indicators,ema,wilder
from backend.app.research import clean_bars,demo_bars,parse_info,FRAMES

@pytest.fixture
def client(tmp_path,monkeypatch):
 monkeypatch.setenv('DATA_DIR',str(tmp_path));monkeypatch.setenv('ENABLE_PUBLIC_DATA','false')
 with TestClient(app) as c: yield c

def fixture(prices):
 return [dict(open=p,high=p+1,low=p-1,close=p,volume=100,session='2024-01-01',time=f'{i}') for i,p in enumerate(prices)]

def test_averages_and_warmup():
 a=indicators(fixture(list(range(100,350))))
 assert a['sma20'][18] is None and a['sma20'][19]==109.5
 assert a['ema20'][19]==109.5 and a['ema20'][20]==110.5
 assert a['sma200'][198] is None and a['sma200'][199]==199.5
 assert a['macd'][24] is None and a['macd'][25]==7
 assert a['macd_signal'][32] is None and a['macd_signal'][33]==7
 assert a['bb_upper'][19]==pytest.approx(109.5+2*math.sqrt(33.25))
 assert a['atr'][13]==2 and a['support'][19]==99 and a['resistance'][19]==120

def test_rsi_edges_and_wilder():
 for prices,expected in [(range(100,130),100),(range(130,100,-1),0),([100]*30,50)]:
  a=indicators(fixture(list(prices)));assert a['rsi'][13] is None;assert a['rsi'][14]==expected
 assert wilder([1,2,3,4],3)==[None,None,2,pytest.approx(8/3)]

def test_no_future_information():
 b=demo_bars('INFY.NS','1Y');short=indicators(b[:233]);full=indicators(b)
 for k in short: assert short[k]==full[k][:233],k

def test_supertrend_direction_and_range():
 b=fixture([100]*30+[120]*25+[70]*25);a=indicators(b)
 assert a['supertrend'][8] is None and a['supertrend_direction'][30]==1 and a['supertrend_direction'][55]==-1
 assert a['supertrend'][30]<120 and a['supertrend'][55]>70

def test_vwap_session_reset_and_missing():
 b=fixture([100,110,120,130,140]);b[1]['volume']=300;b[2]['volume']=None;b[3]['session']=b[4]['session']='2024-01-02'
 assert indicators(b,True)['vwap']==[100,107.5,None,130,135]
 assert all(v is None for v in indicators(b)['vwap'])

def test_clean_invalid_duplicate_and_order():
 b=dict(time='2024-01-01T09:15:00+05:30',open=100,high=105,low=98,close=101,volume=20)
 rows=[{**b,'time':'2024-01-02T09:15:00+05:30'},b,{**b,'close':102},{**b,'time':'2024-01-03','high':90},{**b,'time':'2024-01-04','volume':float('nan')},{**b,'time':'2099-01-01'}]
 out=clean_bars(rows);assert len(out)==3 and out[0]['close']==102 and out[0]['session']=='2024-01-01' and out[-1]['volume'] is None

def test_profile_units_and_missing():
 m=parse_info({'returnOnEquity':.25,'debtToEquity':125,'heldPercentInsiders':.51,'trailingAnnualDividendYield':.012,'trailingPE':float('nan')})
 assert m['roe']==25 and m['debt_equity']==1.25 and m['insider_holding']==51 and m['dividend_yield']==1.2 and m['pe'] is None and m['promoter_holding'] is None

def test_history_all_frames(client):
 for frame in FRAMES:
  r=client.get('/api/research/history/INFY.NS',params={'frame':frame});assert r.status_code==200;d=r.json();assert d['quality']=='demo' and d['asof'] is None and d['bars'];assert all(len(v)==len(d['bars']) for v in d['series'].values());assert d['warmup_bars']>0
 assert client.get('/api/research/history/INFY.NS?frame=bad').status_code==422
 assert client.get('/api/research/history/AAPL.US').status_code==422
 assert client.get('/api/research/history/UNKNOWN.BO').status_code==404

def test_demo_profile_search_peers(client):
 d=client.get('/api/research/profile/INFY').json();assert not d['quarters'] and not d['news'] and all(v is None for v in d['metrics'].values())
 assert client.get('/api/research/search?q=infosys').json()[0]['symbol']=='INFY.NS'
 assert client.get('/api/research/peers/INFY').json()['peers'][0]['symbol']=='TCS.NS'
 assert client.get('/api/health').json()['phase']>=2
 assert 'research-chart' in client.get('/').text and client.get('/research.js').status_code==200

def test_public_failure_never_fakes(client,monkeypatch):
 import backend.app.research as research
 client.app.state.market.public=True
 def fail(*a): raise RuntimeError('provider offline')
 monkeypatch.setattr(research,'yahoo_history',fail)
 assert client.get('/api/research/history/INFY').status_code==503

def test_public_adapter_mock_and_cache(client,monkeypatch):
 import backend.app.research as research
 client.app.state.market.public=True;calls=[]
 def history(s,f): calls.append((s,f));return demo_bars('INFY.NS',f),[] # fixture only, never a real public claim
 monkeypatch.setattr(research,'yahoo_history',history)
 for _ in range(2):
  d=client.get('/api/research/history/500325.BO').json();assert d['symbol']=='500325.BO' and d['quality']=='public' and d['asof']
 assert calls==[('500325.BO','1Y')]


def test_daily_ranges_consistent_and_roce():
 from backend.app.research import roce_from_statements
 assert demo_bars('INFY.NS','1M')==demo_bars('INFY.NS','1Y')
 assert demo_bars('INFY.NS','5Y')[-1]['close']==demo_bars('INFY.NS','1Y')[-1]['close']
 class Table(dict):
  @property
  def columns(self): return list(self)
 i=Table({'2024':{'EBIT':30},'2023':{'EBIT':20}}); b=Table({'2024':{'TotalAssets':200,'CurrentLiabilities':40},'2023':{'TotalAssets':160,'CurrentLiabilities':20}})
 assert roce_from_statements(i,b)==20
 assert roce_from_statements(i,Table({'2024':{}})) is None
