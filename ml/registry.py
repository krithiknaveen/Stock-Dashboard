"""Local trusted registry. Native model formats, tensor-only LSTM state, JSON coefficients."""
import hashlib,json,os,re,tempfile,shutil
from pathlib import Path
from datetime import datetime,timezone
import numpy as np
import pandas as pd
from .data import feature_matrix,features,fingerprint
from .models import Ensemble,SequenceNet,sequences
from .barriers import evaluate
from .backtest import Costs
from .pipeline import run
from sklearn.linear_model import Ridge
from scipy.special import expit
import torch
from xgboost import XGBClassifier
from lightgbm import Booster

def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def symbol_ok(s): return bool(re.fullmatch(r'[A-Z0-9][A-Z0-9&_-]{0,24}\.NS',s))
def dump(p,obj): p.write_text(json.dumps(obj,allow_nan=False),encoding='utf8')

def fit_publish(d,b,symbol,source,base,*,horizon=5,threshold=.70,epochs=8,reviewed=False):
    if not symbol_ok(symbol) or not .70<=threshold<=.95: raise ValueError('NSE symbol and threshold 0.70–0.95 required')
    if not 2<=horizon<=20 or not 1<=epochs<=100: raise ValueError('Invalid training settings')
    report=run(d,b,symbol,source,horizon=horizon,threshold=threshold,epochs=epochs)
    if (report['data_hash'],report['benchmark_hash'],report['symbol'],report['source'],report['horizon'],report['epochs'])!=(fingerprint(d),fingerprint(b),symbol,source,horizon,epochs): raise ValueError('Evaluation mismatch')
    f,names=features(d,b,horizon); x=f[names].to_numpy(); y=(f.forward_return.to_numpy()>0).astype(int); ca=np.arange(len(f)-100,len(f)); tr=np.flatnonzero(f.label_end.to_numpy()<f.index[ca[0]].to_datetime64())
    if len(tr)<252: raise ValueError('Insufficient final fit observations')
    m=Ensemble(epochs=epochs).fit(x,y,tr,ca); reg=Ridge(alpha=1).fit(m.raw(x,ca),f.forward_return.to_numpy()[ca]); root=Path(base)/('fixture_registry' if source=='synthetic_fixture' else 'registry')/symbol; root.mkdir(parents=True,exist_ok=True); stage=Path(tempfile.mkdtemp(dir=root,prefix='.stage-'))
    try:
        m.xgb.save_model(stage/'xgb.json'); m.lgb.booster_.save_model(str(stage/'lgb.txt')); torch.save(m.net.state_dict(),stage/'lstm.pt')
        dump(stage/'parameters.json',{'features':names,'mean':m.scaler.mean_.tolist(),'scale':m.scaler.scale_.tolist(),'meta_coef':m.meta.coef_[0].tolist(),'meta_intercept':float(m.meta.intercept_[0]),'return_coef':reg.coef_.tolist(),'return_intercept':float(reg.intercept_)})
        report['generated_at']=datetime.now(timezone.utc).isoformat(); d.to_csv(stage/'stock.csv',index_label='date'); b.to_csv(stage/'nifty.csv',index_label='date'); dump(stage/'report.json',report); costs=Costs(**report['costs']); score=evaluate(d,report['predictions'],horizon,threshold,costs); dump(stage/'scorecard.json',score)
        manifest={'schema':1,'symbol':symbol,'source':source,'reviewed':bool(reviewed and source!='synthetic_fixture'),'created':datetime.now(timezone.utc).isoformat(),'data_end':str(d.index[-1].date()),'label_end':str(f.label_end.iloc[-1].date()),'horizon':horizon,'threshold':threshold,'data_hash':fingerprint(d),'benchmark_hash':fingerprint(b),'files':{p.name:digest(p) for p in stage.iterdir()}}
        dump(stage/'manifest.json',manifest); version=digest(stage/'manifest.json')[:24]; stage.rename(root/version); tmp=root/('.pointer-'+version); tmp.write_text(version); os.replace(tmp,root/'current'); return version
    finally:
        if stage.exists(): shutil.rmtree(stage)

def read_bundle(root,symbol):
    if not symbol_ok(symbol): raise ValueError('Invalid symbol')
    root=Path(root)/symbol; v=(root/'current').read_text().strip()
    if not re.fullmatch('[a-f0-9]{24}',v): raise ValueError('Invalid pointer')
    p=root/v; mf=p/'manifest.json'; m=json.loads(mf.read_text()); expected={'xgb.json','lgb.txt','lstm.pt','parameters.json','report.json','scorecard.json','stock.csv','nifty.csv'}
    if digest(mf)[:24]!=v or m['symbol']!=symbol or m['schema']!=1 or set(m['files'])!=expected or any(digest(p/k)!=h for k,h in m['files'].items()): raise ValueError('Model integrity check failed')
    return p,m,json.loads((p/'report.json').read_text()),json.loads((p/'scorecard.json').read_text())

def infer(path,manifest,d,b):
    if str(d.index[-1].date())<manifest['data_end']: raise ValueError('Inference input predates training data')
    # Validate historical prefix against the exact training snapshot to catch revisions/splits.
    cut=pd.Timestamp(manifest['data_end']); prefix=d.loc[:cut]; bp=b.loc[:cut]
    if fingerprint(prefix)!=manifest['data_hash'] or fingerprint(bp)!=manifest['benchmark_hash']: raise ValueError('Training history changed; retrain before inference')
    params=json.loads((path/'parameters.json').read_text()); f=feature_matrix(d,b).dropna(); names=params['features']
    if len(f)<12 or f.index[-1]!=d.index[-1] or list(f.columns)!=names: raise ValueError('Latest features incomplete')
    x=f[names].to_numpy(); xgb=XGBClassifier(); xgb.load_model(path/'xgb.json'); lgb=Booster(model_file=str(path/'lgb.txt')); net=SequenceNet(len(names)); net.load_state_dict(torch.load(path/'lstm.pt',map_location='cpu',weights_only=True)); net.eval()
    with torch.no_grad(): p=float(torch.sigmoid(net(torch.tensor(sequences((x-np.array(params['mean']))/np.array(params['scale']))[-1:])))[0])
    raw=np.array([xgb.predict_proba(x[-1:])[0,1],lgb.predict(x[-1:])[0],p]); prob=float(expit(raw@params['meta_coef']+params['meta_intercept'])); expected=float(raw@params['return_coef']+params['return_intercept']); import shap
    vals=np.asarray(shap.TreeExplainer(xgb).shap_values(x[-1:]))[0]; explanation=[{'feature':names[i],'xgb_log_odds_contribution':float(vals[i])} for i in np.argsort(abs(vals))[-3:][::-1]]
    return {'probability_up':prob,'expected_gross_return':expected,'xgb_shap':explanation}
