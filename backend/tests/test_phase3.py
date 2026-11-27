import json
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from backend.app.main import app
from ml.data import fixture,features,validate
from ml.pipeline import folds,run
from ml.backtest import Costs,simulate
from ml.models import sequences

@pytest.fixture(scope='module')
def bars(): return fixture(540),fixture(540,43)

def test_feature_prefix(bars):
 d,b=bars; a,cols=features(d,b); c,_=features(d.iloc[:400],b.iloc[:400]); pd.testing.assert_frame_equal(a.loc[c.index,cols],c[cols])

def test_invalid_data(bars):
 d,b=bars; bad=d.copy(); bad.iloc[0,0]=np.nan
 with pytest.raises(ValueError): validate(bad)
 with pytest.raises(ValueError): validate(d.iloc[::-1])
 with pytest.raises(ValueError): features(d,b.iloc[1:])

def test_purge_and_unique_oos(bars):
 d,b=bars; f,_=features(d,b); seen=[]
 for tr,ca,te in folds(f,min_train=100,cal_size=60,test_size=37):
  assert f.label_end.iloc[tr].max()<f.index[ca[0]]; assert f.label_end.iloc[ca].max()<f.index[te[0]]; seen.extend(te)
 assert seen==sorted(set(seen)) and seen

def test_sequences_causal():
 x=np.arange(100).reshape(50,2); np.testing.assert_equal(sequences(x)[:30],sequences(x[:30])); np.testing.assert_equal(sequences(x)[20,-1],x[20])

def test_costs():
 c=Costs(); assert c.fee(100000,True)>100; assert c.fee(100000,False)>100; assert c.reserve(1000,pd.Timestamp('2025-01-01'),pd.Timestamp('2025-01-07'))==208; assert c.reserve(-100,pd.Timestamp('2025-01-01'),pd.Timestamp('2025-01-07'))==0

def test_next_open_nonoverlap(bars):
 d,b=bars; p=pd.Series(.9,index=d.index[200:220]); r=simulate(d,b,p); t=r['trades']; assert len(t)==4; assert t[0]['entry_date']==str(d.index[201].date()); assert t[0]['exit_date']==str(d.index[205].date()); assert t[0]['entry']==pytest.approx(d.open.iloc[201]*1.0005); assert t[1]['entry_date']>t[0]['exit_date']; assert r['equity'][-1]['strategy']==pytest.approx(1e6+sum(x['net_pnl'] for x in t)); assert r['metrics']['fees']>0

def test_no_trade(bars):
 d,b=bars; r=simulate(d,b,pd.Series(.3,index=d.index[200:220])); assert r['metrics']['trades']==0 and r['metrics']['win_rate'] is None and r['metrics']['net_return']==0

def test_report_api_refuses_fixture(tmp_path,monkeypatch):
 monkeypatch.setenv('DATA_DIR',str(tmp_path)); monkeypatch.setenv('ENABLE_PUBLIC_DATA','false')
 with TestClient(app) as c:
  assert c.get('/api/performance').json()['status']=='not_evaluated'; (tmp_path/'model_report.json').write_text(json.dumps({'schema':1,'source':'synthetic_fixture','folds':[1],'predictions':[1]})); assert c.get('/api/performance').json()['status']=='invalid'; assert c.get('/api/health').json()['phase']>=3

def test_full_ensemble_fixture(bars):
 d,b=bars; r=run(d,b,'TEST.NS','synthetic_fixture',epochs=1,min_train=120,cal_size=60,test_size=150); assert len(r['folds'])>=2; assert set(r['metrics']['base_models'])=={'xgb','lgbm','lstm'}; assert all(0<=q['probability_up']<=1 and len(q['xgb_shap'])==3 for q in r['predictions']); assert r['metrics']['n']==len(r['predictions']); assert all(a['selected']>=b['selected'] for a,b in zip(r['thresholds'],r['thresholds'][1:])); json.dumps(r,allow_nan=False)
