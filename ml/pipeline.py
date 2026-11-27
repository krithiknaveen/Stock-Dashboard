"""Expanding walk-forward evaluation with purged fit/calibration/test boundaries."""
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score,precision_score,recall_score,brier_score_loss,log_loss
from .data import features,fingerprint
from .models import Ensemble
from .backtest import Costs,simulate
from dataclasses import asdict

def folds(frame,min_train=252,cal_size=100,test_size=63):
    dates=frame.index; ends=frame.label_end.to_numpy(dtype='datetime64[ns]'); dt=dates.to_numpy(); n=len(dates)
    # A label must finish strictly before the next partition begins.
    for start in range(min_train+cal_size+20,n,test_size):
        cal_candidates=np.flatnonzero((np.arange(n)<start)&(ends<dt[start])); cal=cal_candidates[-cal_size:]; train=np.flatnonzero((np.arange(n)<cal[0])&(ends<dt[cal[0]])); test=np.arange(start,min(n,start+test_size))
        if len(train)>=min_train and len(cal)==cal_size: yield train,cal,test

def metrics(y,p):
    pred=p>=.5; return {'n':len(y),'accuracy':float(accuracy_score(y,pred)),'precision':float(precision_score(y,pred,zero_division=0)) if pred.any() else None,'recall':float(recall_score(y,pred,zero_division=0)) if y.any() else None,'brier':float(brier_score_loss(y,p)),'log_loss':float(log_loss(y,p,labels=[0,1])),'always_up_accuracy':float(y.mean()),'majority_baseline_accuracy':float(max(y.mean(),1-y.mean()))}

def run(d,b,symbol,source,*,horizon=5,threshold=.65,capital=1_000_000,epochs=8,costs=Costs(),explain=True,min_train=252,cal_size=100,test_size=63):
    if not 2<=horizon<=20 or not .5<=threshold<=1 or not 1<=epochs<=100 or capital<=0: raise ValueError('Invalid settings')
    f,names=features(d,b,horizon); x=f[names].to_numpy(); y=(f.forward_return.to_numpy()>0).astype(int); predictions=[]; details=[]; foldlog=[]; baseline=[]
    for k,(tr,ca,te) in enumerate(folds(f,min_train,cal_size,test_size)):
        model=Ensemble(seed=42+k,epochs=epochs).fit(x,y,tr,ca); p=model.predict(x,te); raw=model.raw(x,te); calraw=model.raw(x,ca)
        # Expected gross return estimated via a regularized regression fit on calibration only.
        from sklearn.linear_model import Ridge
        reg=Ridge(alpha=1).fit(calraw,f.forward_return.to_numpy()[ca]); exp=reg.predict(raw)
        shap=model.explain(x,te,names) if explain else [[] for _ in te]; predictions.extend(zip(te,p)); baseline.extend([int(y[tr].mean()>=.5)]*len(te))
        for j,q,r,a,sh in zip(te,p,exp,raw,shap): details.append({'date':str(f.index[j].date()),'probability_up':float(q),'expected_gross_return':float(r),'actual_gross_return':float(f.forward_return.iloc[j]),'label':int(y[j]),'xgb':float(a[0]),'lgbm':float(a[1]),'lstm':float(a[2]),'fold':k+1,'xgb_shap':sh})
        foldlog.append({'fold':k+1,'train_start':str(f.index[tr[0]].date()),'train_end':str(f.index[tr[-1]].date()),'train_label_end':str(f.label_end.iloc[tr[-1]].date()),'cal_start':str(f.index[ca[0]].date()),'cal_end':str(f.index[ca[-1]].date()),'cal_label_end':str(f.label_end.iloc[ca[-1]].date()),'test_start':str(f.index[te[0]].date()),'test_end':str(f.index[te[-1]].date()),'metrics':metrics(y[te],p)})
    if not predictions: raise ValueError('Insufficient data for purged walk-forward folds; supply at least ~500 daily bars')
    ids=np.array([i for i,p in predictions]); p=np.array([p for i,p in predictions]); yy=y[ids]; series=pd.Series(p,index=f.index[ids]); perf=metrics(yy,p); perf['train_majority_accuracy']=float(np.mean(yy==baseline)); perf['base_models']={key:metrics(yy,np.array([d[key] for d in details])) for key in ['xgb','lgbm','lstm']}; sensitivity=[]
    for t in sorted(set([.5,.55,.6,.65,.7,.75,.8,threshold])):
        selected=p>=t; n=int(selected.sum()); wins=int(yy[selected].sum()); rate=wins/n if n else None
        # Wilson interval is descriptive only; overlapping labels violate independence.
        z=1.96; center=(rate+z*z/(2*n))/(1+z*z/n) if n else None; half=z*np.sqrt(rate*(1-rate)/n+z*z/(4*n*n))/(1+z*z/n) if n else None
        sim=simulate(d,b,series,t,capital,horizon,costs)
        sensitivity.append({'threshold':t,'selected':n,'coverage':n/len(p),'signals_lost':int((p>=.5).sum())-n,'directional_precision':rate,'wilson_descriptive':[max(0,float(center-half)),min(1,float(center+half))] if n else None,'trade_count':sim['metrics']['trades'],'net_return':sim['metrics']['net_return'],'trade_win_rate':sim['metrics']['win_rate']})
    calibration=[]
    for i in range(10):
        mask=(p>=i/10)&((p<(i+1)/10) if i<9 else (p<=1));
        if mask.any(): calibration.append({'bin':i,'n':int(mask.sum()),'mean_probability':float(p[mask].mean()),'observed_frequency':float(yy[mask].mean())})
    return {'schema':1,'model_version':'0.3.0','source':source,'symbol':symbol,'benchmark':'^NSEI','data_hash':fingerprint(d),'benchmark_hash':fingerprint(b),'data_start':str(d.index[0].date()),'data_end':str(d.index[-1].date()),'horizon':horizon,'capital':capital,'epochs':epochs,'costs':asdict(costs),'features':names,'metrics':perf,'folds':foldlog,'thresholds':sensitivity,'calibration':calibration,'backtest':simulate(d,b,series,threshold,capital,horizon,costs),'predictions':details,'limitations':['Single preselected symbol; no portfolio or survivorship adjustment.','Daily next-open entry, fixed horizon close exit, long only, no stops or targets yet.','Gross NIFTY price index comparator, not investable total-return fund.','Constant current cost scenario across history; conservative per-winning-trade tax reserve, no loss offsets, surcharge or annual reconciliation.','Overlapping labels; directional accuracy is not independent trade win rate.','No dividend cash, point-in-time fundamentals or sentiment; split windows rejected by downloader.','Threshold table is exploratory on the same OOS predictions, not a second untouched validation set.','SHAP explains the XGBoost component raw margin, not the entire ensemble.']}
