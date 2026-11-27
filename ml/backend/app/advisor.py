"""Read-only local registry and delayed scanner. ML libraries imported on demand."""
from datetime import datetime,timedelta,time
from pathlib import Path
import os,json,math
from fastapi import APIRouter,Request,Query,HTTPException
from .calendar import IST,session
from .research import symbol,yahoo_history,demo_bars
from .catalog import CAT
router=APIRouter(prefix='/api/advisor')
DISCLAIMER='Educational tool, not investment advice. Markets are risky; you can lose money. Past performance does not guarantee future results. Not SEBI-registered advice. Consult a SEBI-registered advisor.'

def base(): return Path(os.getenv('DATA_DIR',str(Path(__file__).resolve().parents[2]/'data')))
def local(request):
    # Avoid exposing personal paper research when deployed publicly; same local-first rule as settings.
    if getattr(request.state,'account',None): return
    import secrets
    token=os.getenv('ADMIN_TOKEN','')
    if os.getenv('PUBLIC_DEPLOYMENT','false').lower()=='true' and not token: raise HTTPException(503,'Private research disabled on public deployment without admin token')
    if token and not secrets.compare_digest(request.headers.get('x-admin-token',''),token): raise HTTPException(401,'Admin token required')

def plan_state(p,now):
    return 'stale' if now>=datetime.fromisoformat(p['valid_until']) else 'paper_candidate'

def drift_reasons(root,symbol,version,now):
    if os.getenv('REQUIRE_DRIFT_CHECK','false').lower()!='true': return []
    try:
        d=json.loads((root/'maintenance'/f'{symbol}.json').read_text()); age=now-datetime.fromisoformat(d['checked_at'])
        if d.get('model_version')==version and timedelta(0)<=age<=timedelta(hours=48) and d['status']=='no_rule_triggered': return []
    except (OSError,ValueError,KeyError,TypeError): pass
    return ['Drift diagnostic unavailable, stale, insufficient, or flagged. Paper candidate withheld.']

@router.get('')
def overview(request:Request,sector:str='',capital:float=Query(1000000,gt=0,le=1e10),risk:float=Query(.01,gt=0,le=.02),daily_loss:float=Query(0,ge=0,le=1e10),existing_exposure:float=Query(0,ge=0,le=1e10)):
    local(request); now=datetime.now(IST); candidates=[]; history=[]; models=[]; notes=[]; root=base(); blocked=daily_loss>=capital*.02 or existing_exposure>=capital*.20
    if blocked: notes.append('Do not trade now: daily loss or single-name exposure limit reached (self-reported).')
    from .intelligence import risk
    event_risk=risk(request.app.state.intelligence.store,now)
    if event_risk['blocked']:
        blocked=True; notes.extend(event_risk['reasons'])
    try:
        from ml.registry import read_bundle
        from ml.advisor import eligibility
        from ml.barriers import size
        from ml.backtest import Costs
    except ImportError: return {'status':'ml_not_installed','candidates':[],'history':[],'models':[],'notes':['Install requirements-ml.txt. No actionable predictions.'],'disclaimer':DISCLAIMER}
    for d in sorted((root/'registry').glob('*.NS')):
        try:
            path,m,r,s=read_bundle(root/'registry',d.name); reasons=eligibility(m,r,s,now); reasons.extend(drift_reasons(root,d.name,path.name,now)); models.append({'symbol':d.name,'version':path.name,'source':m['source'],'accuracy':r['metrics']['accuracy'],'n':r['metrics']['n'],'barrier_win_rate':s['win_rate'],'barrier_trades':s['trades'],'net_return':s['net_return'],'reasons':reasons,'replay':s['records'][-100:]})
        except (ValueError,OSError,KeyError,TypeError): notes.append(f'{d.name}: registry invalid; blocked.')
    modelmap={m['symbol']:m for m in models}
    plan_root=request.app.state.vault.path if getattr(request.state,'account',None) else root
    for f in sorted((plan_root/'plans').glob('*.json'),reverse=True):
        if f.name.endswith('.outcome.json'): continue
        try:
            p=json.loads(f.read_text()); state=plan_state(p,now); out=f.with_suffix('.outcome.json'); result=json.loads(out.read_text()) if out.exists() else None; history.append({'symbol':p['symbol'],'decision':p['decision'],'status':state,'outcome':result,'probability':p['probability_up'],'model_version':p['model_version']}); meta=next((x for x in CAT.values() if x['symbol']==p['symbol']),{}); m=modelmap.get(p['symbol']);
            if state!='paper_candidate' or not m or m['version']!=p['model_version'] or m['reasons'] or blocked or (sector and meta.get('sector')!=sector): continue
            if p['source'] not in ('yahoo_daily_unverified','user_csv_unverified') or result: continue
            c=Costs(**p['costs']); cap=max(0,min(.20,.20-existing_exposure/capital)); sizing=size(capital,risk,p['entry_high'],p['stop'],c,cap) if cap else {'qty':0,'capital_required':0,'planned_loss':0,'risk_budget':capital*risk}; p['sizing']=sizing; p['sector']=meta.get('sector','Unknown'); p['reward_risk']=(p['target']-p['entry_high'])/(p['entry_high']-p['stop']); candidates.append(p)
        except (ValueError,OSError,KeyError,TypeError,ZeroDivisionError): notes.append('Invalid paper-plan record skipped.')
    candidates.sort(key=lambda p:p['probability_up'],reverse=True)
    return {'status':'paper_only' if candidates else 'hold','candidates':candidates,'history':history[:200],'models':models,'notes':notes+['Paper research only. No real-time entitlement, exchange circuit/halts or news clearance; do not place live orders. Each candidate uses its own risk budget; quantities are not a combined portfolio allocation.'],'disclaimer':DISCLAIMER,'session':session(now)}

def scan_rows(bars,now,quality):
    # Only completed regular-session five-minute candles, and compare same-session bars.
    today=now.date(); a=[]
    for b in bars:
        t=datetime.fromisoformat(b['time']).astimezone(IST)
        if t.date()==today and time(9,15)<=t.time()<time(15,30) and t+timedelta(minutes=5)<=now: a.append(b)
    if quality=='demo': return {'status':'demo_disabled','observations':[],'reason':'Synthetic candles cannot produce market scanner observations.'}
    if len(a)<7: return {'status':'unavailable','observations':[],'reason':'Need at least seven complete five-minute bars from today.'}
    ts=[datetime.fromisoformat(x['time']) for x in a]
    if ts[0].astimezone(IST).time()!=time(9,15) or any(b-a!=timedelta(minutes=5) for a,b in zip(ts,ts[1:])): return {'status':'unavailable','observations':[],'reason':'Incomplete regular-session candle sequence.'}
    last=a[-1]; previous=a[:-1]; close=last['close']; opening=a[:3]; obs=[]
    if close>max(x['high'] for x in opening): obs.append('Above first 15-minute range')
    if close<min(x['low'] for x in opening): obs.append('Below first 15-minute range')
    if close>max(x['high'] for x in previous[-20:]): obs.append('Breakout above recent bars')
    if close<min(x['low'] for x in previous[-20:]): obs.append('Breakdown below recent bars')
    volumes=[x['volume'] for x in previous[-20:] if x.get('volume') is not None]; mean=sum(volumes)/len(volumes) if volumes else 0
    ratio=last['volume']/mean if mean and last.get('volume') is not None else None
    if ratio is not None and ratio>=2: obs.append('Volume at least 2× prior-bar average')
    momentum=close/a[-7]['close']-1
    if abs(momentum)>=.01: obs.append('30-minute momentum above 1% in magnitude')
    prior=[x for x in bars if datetime.fromisoformat(x['time']).astimezone(IST).date()<today and datetime.fromisoformat(x['time']).astimezone(IST).time()==time(15,25)]
    gap=a[0]['open']/prior[-1]['close']-1 if prior else None
    if gap is not None and abs(gap)>=.01: obs.append('Opening gap ≥1% in magnitude')
    return {'status':'stale_observation' if (now-ts[-1]-timedelta(minutes=5)).total_seconds()>1200 else 'observed_unverified','observations':obs,'asof':last['time'],'close':close,'volume_ratio':ratio,'momentum':momentum,'gap':gap,'freshness_seconds':max(0,(now-ts[-1]-timedelta(minutes=5)).total_seconds()),'reason':'Descriptive scanner only; unknown feed latency, no validated intraday model.'}

@router.get('/scanner/{ticker}')
async def scanner(ticker:str,request:Request):
    local(request); s=symbol(ticker); now=datetime.now(IST)
    if not s.endswith('.NS'): raise HTTPException(422,'NSE stocks only')
    if not request.app.state.market.public: return {'symbol':s,'status':'demo_disabled','observations':[],'reason':'Enable public data; no scanner signals from demo.'}
    if session(now)['state']!='Scheduled open' or now.time()>=time(15,15): return {'symbol':s,'status':'hold','observations':[],'reason':'Outside regular scanner window; no new intraday setups after 15:15 IST.'}
    try:
        bars,_=await request.app.state.research.cached(('scanner',s),lambda:yahoo_history(s,'5m'),60); result=scan_rows(bars,now,'public'); return {'symbol':s,**result}
    except Exception: return {'symbol':s,'status':'unavailable','observations':[],'reason':'Provider history unavailable.'}
