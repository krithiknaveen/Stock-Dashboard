import json
from datetime import datetime,timedelta
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.advisor import plan_state,scan_rows
from backend.app.calendar import IST
from ml.barriers import levels,size,replay,evaluate
from ml.registry import fit_publish,read_bundle,infer
from ml.advisor import eligibility,next_session,last_complete
from ml.data import fixture

@pytest.fixture(scope='module')
def candles():
    return pd.DataFrame([[100,101,99,100,1000],[100,105,97,101,1000],[95,99,94,96,1000]],index=pd.to_datetime(['2026-11-25','2026-11-26','2026-11-27']),columns=['open','high','low','close','volume'])

def test_position_size():
    r=size(100000,.01,100,98); assert r['qty']>0 and r['capital_required']<=20000 and r['planned_loss']<=1000
    assert size(5,.01,100,98)['qty']==0
    with pytest.raises(ValueError): size(100000,.03,100,98)

def test_ambiguous_stop_first(candles):
    r=replay(candles,'2026-11-25',levels(100),2); assert r['status']=='stop_loss' and r['net_pnl']<0

def test_stop_gap(candles):
    d=candles.copy(); d.iloc[1]=[100,101,99,100,1000]; r=replay(d,'2026-11-25',levels(100),2); assert r['status']=='stop_gap' and r['exit']<95

def test_no_entry_gap(candles):
    d=candles.copy(); d.iloc[1]=[103,105,102,104,1000]; assert replay(d,'2026-11-25',levels(100),2)['status']=='expired_no_entry'

def test_target_time_exit(candles):
    d=candles.copy(); d.iloc[1]=[100,105,99,103,1000]; assert replay(d,'2026-11-25',levels(100),2)['status']=='target'
    d.iloc[1:]=[[100,101,99,100,1000],[101,102,99,101,1000]]; assert replay(d,'2026-11-25',levels(100),2)['status']=='time_exit'; assert replay(d.iloc[:2],'2026-11-25',levels(100),2)['status']=='open_paper'

def test_calendar_expiry():
    now=datetime(2026,11,27,9,15,tzinfo=IST); assert str(last_complete(now))=='2026-11-26'; assert str(next_session(now.date()))=='2026-11-30'; assert plan_state({'valid_until':now.isoformat()},now)=='stale'

def test_scanner_completed_candles():
    start=datetime(2026,11,27,9,15,tzinfo=IST); bars=[dict(time=(start+timedelta(minutes=5*i)).isoformat(),open=100,high=101+i,low=99,close=100+i,volume=1000 if i<6 else 3000) for i in range(8)]; now=start+timedelta(minutes=35); r=scan_rows(bars,now,'public'); assert r['asof']==bars[6]['time'] and r['volume_ratio']==3 and r['observations']; assert scan_rows(bars,now,'demo')['status']=='demo_disabled'; assert scan_rows(bars[1:],now,'public')['status']=='unavailable'

def test_gates_reject_fixture():
    m={'source':'synthetic_fixture','reviewed':False,'data_end':'2026-11-26'}; r={'metrics':{'n':1000,'accuracy':.9,'train_majority_accuracy':.5},'folds':[1,2,3]}; s={'trades':50,'win_rate':.9,'net_return':.1}; assert eligibility(m,r,s,datetime(2026,11,27,tzinfo=IST))

def test_registry_roundtrip_and_tamper(tmp_path):
    d,b=fixture(550),fixture(550,21); v=fit_publish(d,b,'TEST.NS','synthetic_fixture',tmp_path,epochs=1); p,m,r,s=read_bundle(tmp_path/'fixture_registry','TEST.NS'); assert v==p.name and not (tmp_path/'registry').exists() and not m['reviewed']; q=infer(p,m,d,b); assert 0<=q['probability_up']<=1 and len(q['xgb_shap'])==3; assert q==infer(p,m,d,b); bad=d.copy(); bad.iloc[0,4]+=1
    with pytest.raises(ValueError): infer(p,m,bad,b)
    (p/'parameters.json').write_text('{}')
    with pytest.raises(ValueError): read_bundle(tmp_path/'fixture_registry','TEST.NS')

def test_advisor_api_defaults(tmp_path,monkeypatch):
    monkeypatch.setenv('DATA_DIR',str(tmp_path)); monkeypatch.setenv('ENABLE_PUBLIC_DATA','false'); monkeypatch.delenv('ADMIN_TOKEN',raising=False); monkeypatch.setenv('PUBLIC_DEPLOYMENT','false')
    with TestClient(app) as c:
        r=c.get('/api/advisor').json(); assert r['status']=='hold' and not r['candidates']; assert c.get('/api/advisor?risk=.03').status_code==422; assert c.get('/api/advisor/scanner/SBIN.NS').json()['status']=='demo_disabled'; assert c.get('/api/advisor?daily_loss=20000').json()['notes'][0].startswith('Do not trade now'); assert 'AI advisor & swing' in c.get('/').text
        monkeypatch.setenv('ADMIN_TOKEN','secret'); assert c.get('/api/advisor').status_code==401

def test_forward_plan_lifecycle(tmp_path,monkeypatch,candles):
    from ml import advisor
    d=pd.concat([fixture(60).set_axis(pd.bdate_range(end='2026-11-24',periods=60)),candles.iloc[:1]])
    # Inject an explicitly mocked passing model. No market performance is produced or published.
    m={'source':'user_csv_unverified','reviewed':True,'data_end':'2026-11-25','horizon':2,'threshold':.70}; r={'metrics':{'n':300,'accuracy':.8,'train_majority_accuracy':.5},'folds':[1,2,3],'costs':__import__('dataclasses').asdict(__import__('ml.backtest',fromlist=['Costs']).Costs())}; s={'trades':40,'win_rate':.8,'net_return':.1}
    monkeypatch.setattr(advisor,'read_bundle',lambda *a:(tmp_path/'mock-model',m,r,s)); monkeypatch.setattr(advisor,'infer',lambda *a:{'probability_up':.8,'expected_gross_return':.03,'xgb_shap':[]})
    # Use smooth historical bars to pass the descriptive volatility check.
    d.loc[:'2026-11-24',['open','high','low','close']]=[100,101,99,100]
    t=datetime(2026,11,25,16,tzinfo=IST); p=advisor.write_plan(tmp_path,'TEST.NS',d,d,t); assert p['status']=='paper_candidate' and p['valid_until'].startswith('2026-11-26T09:15'); assert advisor.write_plan(tmp_path,'TEST.NS',d,d,t)==p
    outcome=advisor.settle(tmp_path,'TEST.NS',candles,datetime(2026,11,27,16,tzinfo=IST)); assert outcome[0]['status']=='stop_loss'; assert advisor.settle(tmp_path,'TEST.NS',candles,datetime(2026,11,27,16,tzinfo=IST))==[]
