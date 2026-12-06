"""Private Upstox read-only, sampled live quote research. No execution API."""
import asyncio, hashlib, math, statistics, time as clock
from datetime import datetime, timedelta, time
from urllib.parse import quote
import httpx
from fastapi import APIRouter, Request, HTTPException
from .catalog import CAT
from .calendar import IST, session
from .providers import stamp, number

router=APIRouter(prefix='/api/live-desk')
UNIVERSE=tuple(k for k,v in CAT.items() if v['group']=='Stocks')
BASE='https://api.upstox.com'
MAX_AGE=30
REFRESH=15

def dt(x):
    s=stamp(x)
    return datetime.fromisoformat(s).astimezone(IST) if s else None

def age(x,now):
    return (now-x).total_seconds() if x else math.inf

def normalized_quote(raw,key,symbol,now):
    if raw.get('instrument_token')!=key or raw.get('symbol')!=symbol: raise ValueError('instrument mismatch')
    p=number(raw.get('last_price')); trade=dt(raw.get('last_trade_time')); updated=dt(raw.get('timestamp'))
    if not p or p<=0 or trade is None or updated is None: raise ValueError('quote missing timestamp or price')
    a=age(trade,now); b=age(updated,now)
    depth=raw.get('depth') or {}; bids=depth.get('buy') or []; asks=depth.get('sell') or []
    bid=number(bids[0].get('price')) if bids else None; ask=number(asks[0].get('price')) if asks else None
    bqty=number(bids[0].get('quantity')) if bids else None; aqty=number(asks[0].get('quantity')) if asks else None
    spread=(ask-bid)/((ask+bid)/2)*100 if bid and ask and 0<bid<=ask and bqty and aqty and bqty>0 and aqty>0 else None
    return {'price':p,'bid':bid,'ask':ask,'spread_pct':spread,'trade_time':trade.isoformat(),'feed_time':updated.isoformat(),'age_seconds':round(a,1),'fresh':0<=a<=MAX_AGE and 0<=b<=MAX_AGE and trade.date()==now.date() and updated.date()==now.date(),'volume':number(raw.get('volume')),'upper':number(raw.get('upper_circuit_limit')),'lower':number(raw.get('lower_circuit_limit'))}

def complete_bars(raw,now):
    start=datetime.combine(now.date(),time(9,15),IST)
    end=datetime.combine(now.date(),time(15,15),IST)
    # Allow 5 seconds after boundary for provider publication, but never use unfinished bars.
    cutoff=min(end,now-timedelta(seconds=5)); n=int((cutoff-start).total_seconds()//300)
    if n<8: raise ValueError('Need eight completed five-minute bars')
    by={}
    for row in raw:
        if not isinstance(row,list) or len(row)<6: raise ValueError('malformed candle')
        t=dt(row[0]); vals=[number(x) for x in row[1:6]]
        if t is None: raise ValueError('invalid candle timestamp')
        if t<start or t+timedelta(minutes=5)>cutoff: continue
        if (t-start).total_seconds()%300 or t in by or any(x is None for x in vals): raise ValueError('invalid or duplicate candle')
        o,h,l,c,v=vals
        if min(o,h,l,c)<=0 or l>min(o,c) or h<max(o,c) or v<=0: raise ValueError('invalid OHLCV')
        by[t]=(o,h,l,c,v)
    expected=[start+timedelta(minutes=5*i) for i in range(n)]
    if set(expected)!=set(by): raise ValueError('Incomplete current-session bars')
    return [(t,*by[t]) for t in expected]

def ema(values,n):
    a=2/(n+1); out=values[0]
    for v in values[1:]: out=a*v+(1-a)*out
    return out

def evaluate(bars,q,now,market_open):
    base={'signal':'WAIT','score':0,'reason':'No confirmed setup','plan':None}
    if not market_open or session(now)['state']!='Scheduled open' or not time(9,55)<=now.time()<time(15,0): return {**base,'reason':'Outside entry window or exchange status unavailable'}
    if not q['fresh']: return {**base,'reason':'Stale or future quote'}
    if q['spread_pct'] is None or q['spread_pct']>.25: return {**base,'reason':'Missing depth or wide spread'}
    if not bars or len(bars)<8: return {**base,'reason':'Insufficient bars'}
    last=bars[-1]; end=last[0]+timedelta(minutes=5)
    if not 0<=age(end,now)<305 or dt(q['trade_time'])<end: return {**base,'reason':'Quote/candle timing mismatch'}
    closes=[b[4] for b in bars]; prior=bars[-7:-1]; hi=max(b[2] for b in prior); lo=min(b[3] for b in prior)
    vwap=sum((b[2]+b[3]+b[4])/3*b[5] for b in bars)/sum(b[5] for b in bars)
    rv=last[5]/statistics.median(b[5] for b in prior)
    tr=[max(b[2]-b[3],abs(b[2]-a[4]),abs(b[3]-a[4])) for a,b in zip(bars,bars[1:])]; atr=statistics.mean(tr[-14:]); fast=ema(closes,5); slow=ema(closes,8)
    if not atr>0: return {**base,'reason':'No price range'}
    bull=[last[4]>hi,last[4]>vwap,fast>slow,rv>=1.4]
    bear=[last[4]<lo,last[4]<vwap,fast<slow,rv>=1.4]
    base.update({'score':max(sum(bull),sum(bear)),'vwap':round(vwap,2),'relative_volume':round(rv,2),'atr':round(atr,3),'breakout':round(hi,2),'breakdown':round(lo,2),'bar_end':end.isoformat()})
    if all(bear) and q['bid']<lo: return {**base,'signal':'EXIT WATCH','reason':'Confirmed bearish breakdown; review existing long only'}
    if not all(bull): return base
    low=math.ceil(last[4]*100)/100; high=math.floor((low+.35*atr)*100)/100
    stop=math.floor((low-max(atr,.002*low))*100)/100; target=math.ceil((high+2*(high-stop))*100)/100
    if stop<=0 or high<low or not q['upper'] or not q['lower'] or not q['lower']<stop<low<=high<target<q['upper']: return {**base,'reason':'No valid plan within circuit bounds'}
    expiry=min(end+timedelta(minutes=5),datetime.combine(now.date(),time(15,0),IST))
    if now>=expiry: return {**base,'reason':'Setup expired'}
    plan={'entry_low':low,'entry_high':high,'stop':stop,'target':target,'expires_at':expiry.isoformat(),'reward_risk_at_high':round((target-high)/(high-stop),2),'review_exit_by':datetime.combine(now.date(),time(15,0),IST).isoformat()}
    if q['ask']>high: return {**base,'signal':'NO CHASE','reason':'Ask above entry zone','plan':plan}
    if q['ask']<low: return {**base,'signal':'WAIT','reason':'Ask below entry zone','plan':plan}
    return {**base,'signal':'BUY SETUP','reason':'Completed breakout, above VWAP, rising EMA, elevated volume; ask in zone','plan':plan}

class Desk:
    def __init__(self):
        self.lock=asyncio.Lock(); self.token_id=None; self.keys={}; self.day=None; self.bars={}; self.cached=None; self.until=0; self.resolve_until=0
    async def snapshot(self,token):
        async with self.lock:
            now=datetime.now(IST); token_id=hashlib.sha256(token.encode()).digest()
            if self.token_id!=token_id or self.day!=now.date():
                self.keys={}; self.bars={}; self.cached=None; self.until=0; self.token_id=token_id; self.day=now.date(); self.resolve_until=0
            if self.cached and clock.monotonic()<self.until:
                # Cached results may become stale before refresh. Browser also invalidates using quote times.
                return self.cached
            async with httpx.AsyncClient(timeout=4,follow_redirects=False,headers={'Authorization':'Bearer '+token,'Accept':'application/json'}) as client:
                sem=asyncio.Semaphore(5)
                async def get(path,params=None):
                    async with sem:
                        r=await client.get(BASE+path,params=params); r.raise_for_status(); j=r.json()
                        if j.get('status')!='success': raise ValueError('provider rejected request')
                        return j['data']
                async def resolve(s):
                    try:
                        rows=await get('/v2/instruments/search',{'query':s,'exchanges':'NSE','segments':'EQ','instrument_types':'EQ','records':30})
                        matches={r['instrument_key'] for r in rows if r.get('segment')=='NSE_EQ' and r.get('instrument_type')=='EQ' and r.get('trading_symbol')==s and r.get('instrument_key','').startswith('NSE_EQ|')}
                        if len(matches)==1:self.keys[s]=next(iter(matches))
                    except Exception: pass
                if clock.monotonic()>=self.resolve_until:
                    await asyncio.gather(*(resolve(s) for s in UNIVERSE if s not in self.keys)); self.resolve_until=clock.monotonic()+300
                if not self.keys: raise HTTPException(502,'Upstox instrument lookup unavailable; check token and provider access')
                qraw,market=await asyncio.gather(get('/v2/market-quote/quotes',{'instrument_key':','.join(self.keys.values())}),get('/v2/market/status/NSE'),return_exceptions=True)
                if isinstance(qraw,Exception): raise HTTPException(502,'Upstox quote request failed; refresh token or check provider limits')
                now=datetime.now(IST); updated=dt(market.get('last_updated')) if isinstance(market,dict) else None
                market_open=isinstance(market,dict) and market.get('exchange')=='NSE' and market.get('status')=='NORMAL_OPEN' and updated is not None and updated.date()==now.date() and updated<=now
                quotes={}
                for s,key in self.keys.items():
                    try: quotes[s]=normalized_quote(qraw['NSE_EQ:'+s],key,s,now)
                    except (KeyError,TypeError,ValueError): pass
                # Current five-minute bucket is cached only for successfully validated bars. No fallback on failure.
                bucket=int((now-timedelta(seconds=5)).timestamp()//300)
                async def bars_for(s):
                    if self.bars.get(s,(None,))[0]==bucket:return
                    try:
                        raw=await get('/v3/historical-candle/intraday/'+quote(self.keys[s],safe='')+'/minutes/5')
                        self.bars[s]=(bucket,complete_bars(raw['candles'],now))
                    except Exception: self.bars.pop(s,None)
                if market_open and session(now)['state']=='Scheduled open' and time(9,55)<=now.time()<time(15,0):
                    await asyncio.gather(*(bars_for(s) for s,q in quotes.items() if q['fresh']))
                now=datetime.now(IST); rows=[]
                for s in UNIVERSE:
                    q=quotes.get(s)
                    if not q: rows.append({'symbol':s,'signal':'UNAVAILABLE','score':0,'reason':'Instrument or quote unavailable','quote':None,'plan':None});continue
                    q['age_seconds']=round(age(dt(q['trade_time']),now),1); q['fresh']=q['fresh'] and 0<=q['age_seconds']<=MAX_AGE and 0<=age(dt(q['feed_time']),now)<=MAX_AGE
                    b=self.bars.get(s,(None,[])); bars=b[1] if b[0]==bucket else []
                    rows.append({'symbol':s,'quote':q,**evaluate(bars,q,now,market_open)})
                priority={'BUY SETUP':0,'EXIT WATCH':1,'NO CHASE':2,'WAIT':3,'UNAVAILABLE':4}
                rows.sort(key=lambda r:(priority[r['signal']],-r['score'],r['symbol']))
                result={'source':'Upstox exchange quote snapshots (not tick stream)','generated_at':now.isoformat(),'market':market.get('status') if isinstance(market,dict) else 'UNAVAILABLE','schedule':session(now)['state'],'refresh_seconds':REFRESH,'max_quote_age_seconds':MAX_AGE,'rows':rows,'universe_size':len(UNIVERSE),'validation':'Rules only; no measured win rate or prediction confidence'}
                self.cached=result;self.until=clock.monotonic()+5;return result

@router.get('/scan')
async def scan(request:Request):
    if not getattr(request.state,'account',None): raise HTTPException(403,'Private account required')
    state=request.app.state; token=await asyncio.to_thread(state.vault.get,'UPSTOX_ACCESS_TOKEN')
    if not token: raise HTTPException(409,'Connect Upstox access token in API settings')
    if not hasattr(state.market,'live_desk'):state.market.live_desk=Desk()
    return await state.market.live_desk.snapshot(token)
