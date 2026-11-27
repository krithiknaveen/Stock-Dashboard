"""Scheduled staging and distribution drift monitoring. Never promotes automatically."""
import argparse,json,os,logging,time
from pathlib import Path
from datetime import datetime,timezone
from dotenv import load_dotenv
import numpy as np
import pandas as pd
from .data import download,feature_matrix,load_csv
from .registry import read_bundle,fit_publish,symbol_ok
from .advisor import last_complete
from backend.app.calendar import IST
log=logging.getLogger(__name__)
def psi(reference,recent):
    a=np.asarray(reference,dtype=float); b=np.asarray(recent,dtype=float)
    a=a[np.isfinite(a)]; b=b[np.isfinite(b)]
    if len(a)<100 or len(b)<30:return None
    cuts=np.unique(np.quantile(a,np.linspace(.1,.9,9)))
    if len(cuts)<2:return None
    edges=np.r_[-np.inf,cuts,np.inf]; x=np.histogram(a,edges)[0]/len(a); y=np.histogram(b,edges)[0]/len(b)
    x=np.maximum(x,1e-6);y=np.maximum(y,1e-6)
    return float(np.sum((y-x)*np.log(y/x)))
def drift(old,latest):
    if list(old.columns)!=list(latest.columns):raise ValueError('Feature mismatch')
    values={k:psi(old[k],latest[k]) for k in old.columns}; unknown=any(v is None for v in values.values()); flagged=[k for k,v in values.items() if v is not None and v>=.25]
    return {'status':'drift_detected' if flagged else 'insufficient' if unknown else 'no_rule_triggered','psi':values,'flagged':flagged,'reference_rows':len(old),'recent_rows':len(latest),'threshold':.25,'note':'Distribution diagnostic, not forecast accuracy; 0.25 is a heuristic.'}
def save(path,record):
    path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(record,allow_nan=False,indent=2));os.replace(tmp,path)
def run(symbol,root,start,stage=False):
    if not symbol_ok(symbol):raise ValueError('Invalid symbol')
    root=Path(root); now=datetime.now(IST); end=(pd.Timestamp(last_complete(now))+pd.Timedelta(days=1)).date().isoformat(); report={'symbol':symbol,'checked_at':datetime.now(timezone.utc).isoformat(),'source':'yahoo_daily_unverified','status':'unavailable'}
    try:
        d=download(symbol,start,end); b=download('^NSEI',start,end); cutoff=pd.Timestamp(last_complete(now));d=d.loc[:cutoff];b=b.loc[:cutoff];latest=feature_matrix(d,b).dropna()
        try:
            path,m,_,_=read_bundle(root/'registry',symbol); old=feature_matrix(load_csv(path/'stock.csv'),load_csv(path/'nifty.csv')).dropna(); recent=latest.tail(30); reference=old.loc[old.index<recent.index[0]].tail(252);report.update(drift(reference,recent),model_version=path.name,data_end=str(d.index[-1].date()),recent_start=str(recent.index[0].date()),post_training_rows=int((recent.index>pd.Timestamp(m['data_end'])).sum()))
        except (OSError,ValueError,KeyError):report['status']='no_reference_model'
        if stage:
            version=fit_publish(d,b,symbol,'yahoo_daily_unverified',root/'maintenance'/'staging',reviewed=False,epochs=8);report['staged_version']=version
    except Exception as e:
        report.update(status='unavailable',error_type=type(e).__name__);log.warning('Maintenance failed for %s (%s)',symbol,type(e).__name__)
    save(root/'maintenance'/f'{symbol}.json',report);return report
def main():
    load_dotenv();p=argparse.ArgumentParser();p.add_argument('--symbols',required=True);p.add_argument('--start',default='2020-01-01');p.add_argument('--stage',action='store_true');p.add_argument('--interval-hours',type=float,default=0);a=p.parse_args();root=Path(os.getenv('DATA_DIR','data'))
    if a.interval_hours and a.interval_hours<1:p.error('Interval must be at least one hour')
    while True:
        for s in a.symbols.split(','):print(json.dumps(run(s.strip(),root,a.start,a.stage),allow_nan=False),flush=True)
        if not a.interval_hours:break
        time.sleep(a.interval_hours*3600)
if __name__=='__main__':main()
