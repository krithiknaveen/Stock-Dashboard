"""Offline, operator-run daily research plan workflow. Never sends orders."""
import argparse,json,os,math
from datetime import datetime,timedelta,time,timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import pandas as pd
from dotenv import load_dotenv
from .data import download,load_csv,fixture
from .registry import fit_publish,read_bundle,infer,dump,symbol_ok
from .barriers import levels,replay
from .backtest import Costs
from backend.app.calendar import session,IST

DISCLAIMER='Educational tool, not investment advice. Markets are risky; you can lose money. Past performance does not guarantee future results. Not SEBI-registered advice. Consult a SEBI-registered advisor.'
def scheduled(day): return session(datetime.combine(day,time(10),IST))['state']=='Scheduled open'
def next_session(day):
    for i in range(1,15):
        d=day+timedelta(days=i)
        if scheduled(d): return d
    raise ValueError('No verified upcoming regular session')
def last_complete(now):
    for i in range(15):
        d=now.date()-timedelta(days=i)
        if scheduled(d) and (i>0 or now.time()>=time(15,45)): return d
    raise ValueError('No verified completed session')
def eligibility(m,r,s,now):
    reasons=[]
    if m['source'] not in ('yahoo_daily_unverified','user_csv_unverified') or not m['reviewed']: reasons.append('Market-data provenance and corporate actions require local operator review.')
    if now.year!=2026: reasons.append('Exchange calendar year is unverified.')
    if (now.date()-pd.Timestamp(m['data_end']).date()).days not in range(31): reasons.append('Model training data older than 30 calendar days or future-dated.')
    if r['metrics']['n']<200 or r['metrics']['accuracy']<=r['metrics']['train_majority_accuracy']: reasons.append('Insufficient OOS sample or directional baseline not beaten.')
    if s['trades']<30 or s['win_rate'] is None or s['win_rate']<.70 or s['net_return']<=0: reasons.append('Barrier replay requires 30 nonoverlapping completed trades, ≥70% net win rate and positive net return.')
    if len(r['folds'])<3: reasons.append('Fewer than three walk-forward folds.')
    return reasons

def write_plan(base,symbol,d,b,now=None,registry_base=None):
    now=(now or datetime.now(IST)).astimezone(IST); path,m,r,s=read_bundle(Path(registry_base or base)/'registry',symbol); reasons=eligibility(m,r,s,now)
    from backend.app.advisor import drift_reasons
    reasons.extend(drift_reasons(Path(registry_base or base),symbol,path.name,now))
    day=pd.Timestamp(d.index[-1]).date()
    if day!=last_complete(now): reasons.append('Latest bar does not match the last completed scheduled NSE session.')
    if b.index[-1]!=d.index[-1]: reasons.append('Stock and benchmark dates differ.')
    if len(d)<51 or float((d.high.iloc[-1]-d.low.iloc[-1])/d.close.iloc[-1])>.05 or float(d.close.pct_change().tail(20).std())>.04: reasons.append('Do not trade now: high recent volatility or insufficient history.')
    if reasons: return {'status':'hold','symbol':symbol,'reasons':reasons}
    result=infer(path,m,d,b)
    if result['probability_up']<m['threshold'] or result['expected_gross_return']<=0: return {'status':'hold','symbol':symbol,'reasons':['Model probability or expected gross return did not clear the preset threshold.']}
    next_day=next_session(day); expiry=datetime.combine(next_day,time(9,15),IST)
    if now>=expiry: return {'status':'hold','symbol':symbol,'reasons':['Next-open entry window already elapsed.']}
    exit_day=next_day
    for _ in range(m['horizon']-1): exit_day=next_session(exit_day)
    plan={'schema':1,'symbol':symbol,'decision':str(day),'created':now.isoformat(),'valid_until':expiry.isoformat(),'entry_window':expiry.isoformat(),'exit_by':datetime.combine(exit_day,time(15,30),IST).isoformat(),'horizon':m['horizon'],'model_version':path.name,'source':m['source'],'status':'paper_candidate','reference':float(d.close.iloc[-1]),**levels(float(d.close.iloc[-1])),**result,'oos_accuracy':r['metrics']['accuracy'],'oos_n':r['metrics']['n'],'barrier_win_rate':s['win_rate'],'barrier_trades':s['trades'],'costs':r['costs'],'risk_level':'High — unverified execution','note':'Paper research only; no live quote, circuit, exchange halt or event clearance. Expected return is gross fixed-horizon model estimate, not barrier-strategy return.'}
    dest=Path(base)/'plans'; dest.mkdir(parents=True,exist_ok=True); file=dest/f'{symbol}_{day}.json'
    try:
        with file.open('x',encoding='utf8') as f: json.dump(plan,f,allow_nan=False)
    except FileExistsError: return json.loads(file.read_text())
    return plan

def settle(base,symbol,d,now=None):
    now=(now or datetime.now(IST)).astimezone(IST); d=d.loc[:pd.Timestamp(last_complete(now))]; results=[]
    for f in sorted((Path(base)/'plans').glob(f'{symbol}_*.json')):
        if f.name.endswith('.outcome.json'): continue
        p=json.loads(f.read_text()); dest=f.with_suffix('.outcome.json')
        if dest.exists() and json.loads(dest.read_text()).get('status') not in ('awaiting_entry','open_paper'): continue
        decision=pd.Timestamp(p['decision']); day=pd.Timestamp(p['entry_window'][:10]); future=d.loc[d.index>decision]
        if decision not in d.index or not math.isclose(float(d.loc[decision,'close']),p['reference'],rel_tol=1e-10): continue
        if len(future) and future.index[0]!=day: continue
        if any(not scheduled(t.date()) for t in future.index[:p['horizon']]): continue
        if any(next_session(a.date())!=b.date() for a,b in zip(future.index[:p['horizon']],future.index[1:p['horizon']])): continue
        outcome=replay(d,p['decision'],p,p['horizon'],costs=Costs(**p['costs'])); outcome.update(symbol=symbol,decision=p['decision'],model_version=p['model_version'],evaluated_at=now.isoformat()); tmp=dest.with_suffix('.tmp'); dump(tmp,outcome); os.replace(tmp,dest); results.append(outcome)
    return results

def main():
    load_dotenv(); p=argparse.ArgumentParser(description=__doc__); p.add_argument('command',choices=['train','plan','settle']); p.add_argument('--symbol',default='SBIN.NS'); p.add_argument('--account-email',help='For plan/settle in authenticated mode; operator only'); p.add_argument('--start',default='2020-01-01'); p.add_argument('--end',default=datetime.now(IST).date().isoformat()); p.add_argument('--stock-csv'); p.add_argument('--nifty-csv'); p.add_argument('--fixture',action='store_true'); p.add_argument('--reviewed',action='store_true',help='Operator attests source, corporate actions, complete sessions and licensing reviewed; not independent verification'); p.add_argument('--horizon',type=int,default=5); p.add_argument('--threshold',type=float,default=.70); p.add_argument('--epochs',type=int,default=8); a=p.parse_args(); base=Path(os.getenv('DATA_DIR','data')); now=datetime.now(IST)
    if not symbol_ok(a.symbol): p.error('NSE equity symbol required')
    account_base=base
    if a.account_email:
        if a.command=='train':p.error('Training is shared operator research; omit --account-email')
        from backend.app.accounts import Accounts
        user=Accounts(base).find_user(a.account_email)
        if not user:p.error('Account not found')
        account_base=base/'users'/user[0]
    elif a.command!='train' and os.getenv('ENABLE_ACCOUNTS','false').lower()=='true':p.error('Authenticated mode requires --account-email for plans and settlements')
    if a.fixture:
        if a.command!='train' or a.stock_csv or a.nifty_csv: p.error('Fixtures only permitted for isolated training')
        d,b,source=fixture(),fixture(seed=21),'synthetic_fixture'
    elif a.stock_csv and a.nifty_csv: d,b,source=load_csv(a.stock_csv),load_csv(a.nifty_csv),'user_csv_unverified'
    elif a.stock_csv or a.nifty_csv: p.error('Both CSVs required')
    else: d,b,source=download(a.symbol,a.start,a.end),download('^NSEI',a.start,a.end),'yahoo_daily_unverified'
    if not a.fixture:
        cutoff=pd.Timestamp(last_complete(now)); d=d.loc[:cutoff]; b=b.loc[:cutoff]
    if a.command=='train':
        result={'version':fit_publish(d,b,a.symbol,source,base,horizon=a.horizon,threshold=a.threshold,epochs=a.epochs,reviewed=a.reviewed),'source':source}
        if not a.fixture:
            _,_,report,_=read_bundle(base/'registry',a.symbol); tmp=base/'model_report.tmp'; dump(tmp,report); os.replace(tmp,base/'model_report.json')
    else:
        if not a.reviewed: p.error('Review latest source and corporate actions; then explicitly pass --reviewed')
        if a.command=='plan':
            _,m,_,_=read_bundle(base/'registry',a.symbol)
            if m['source']!=source: p.error('Inference source must match training source')
            from backend.app.intelligence import Store,risk
            event_risk=risk(Store(account_base),now)
            result={'status':'hold','symbol':a.symbol,'reasons':event_risk['reasons']} if event_risk['blocked'] else write_plan(account_base,a.symbol,d,b,now,registry_base=base)
        else: result=settle(account_base,a.symbol,d,now)
    print(json.dumps(result,indent=2,allow_nan=False))
if __name__=='__main__': main()
