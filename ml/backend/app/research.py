"""Read-only research adapters. No trading signals or invented company accounts."""
import asyncio, re, random, hashlib, time, logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from collections import OrderedDict
from fastapi import APIRouter, Request, HTTPException, Query
from .catalog import CAT
from .providers import number
from .indicators import indicators
IST=ZoneInfo('Asia/Kolkata'); log=logging.getLogger(__name__)
router=APIRouter(prefix='/api/research')
# period, provider interval, visible bars limit; indicators use available preceding bars.
FRAMES={'1m':('5d','1m',375),'5m':('1mo','5m',375),'15m':('1mo','15m',250),'1h':('1mo','60m',140),'1D':('2y','1d',250),'1M':('2y','1d',22),'3M':('2y','1d',66),'6M':('2y','1d',132),'1Y':('2y','1d',252),'5Y':('5y','1wk',260)}

def symbol(raw):
 s=raw.strip().upper()
 if not re.fullmatch(r'[A-Z0-9][A-Z0-9&_-]{0,24}(?:\.(?:NS|BO))?',s): raise HTTPException(422,'Enter an NSE or BSE equity symbol, e.g. INFY.NS or 500325.BO')
 return s if '.' in s else s+'.NS'

def metadata(s):
 return next((x for x in CAT.values() if x['group']=='Stocks' and x['symbol']==s),None)

def clean_bars(rows):
 out={}
 for row in rows:
  try:
   d=datetime.fromisoformat(str(row['time']).replace('Z','+00:00'))
   if d.tzinfo is None: d=d.replace(tzinfo=IST)
   if d>datetime.now(timezone.utc): continue
   o,h,l,c=[number(row[k]) for k in ('open','high','low','close')]; v=number(row.get('volume'))
   if any(x is None or x<=0 for x in (o,h,l,c)) or h<max(o,c,l) or l>min(o,c): continue
   out[d.timestamp()]={'time':d.astimezone(timezone.utc).isoformat(),'session':d.astimezone(IST).date().isoformat(),'open':o,'high':h,'low':l,'close':c,'volume':v if v is not None and v>=0 else None}
  except (KeyError,ValueError,TypeError,OverflowError): continue
 return [out[k] for k in sorted(out)]

def demo_bars(s,frame):
 # Fixed historical fictional dates, never represent a current quote or actual exchange sessions.
 meta=metadata(s); rng=random.Random(int(hashlib.sha256((s+('daily' if frame in ('1D','1M','3M','6M','1Y','5Y') else frame)).encode()).hexdigest()[:16],16)); intraday=frame in ('1m','5m','15m','1h'); step={'1m':1,'5m':5,'15m':15,'1h':60}.get(frame,0)
 end=datetime(2024,12,31,15,30,tzinfo=IST); times=[]; day=end.date()
 while len(times)<(2000 if not intraday else 750):
  if day.weekday()<5:
   if intraday:
    start=datetime.combine(day,datetime.min.time(),IST).replace(hour=9,minute=15)
    times.extend(reversed([start+timedelta(minutes=i) for i in range(0,375,step)]))
   else: times.append(datetime.combine(day,datetime.min.time(),IST))
  day-=timedelta(days=1)
 p=(meta['example'] if meta else 100)*.8; rows=[]
 for t in sorted(times):
  o=p*(1+rng.uniform(-.004,.004)); p=o*(1+rng.uniform(-.012,.014)); h=max(o,p)*(1+rng.random()*.008); l=min(o,p)*(1-rng.random()*.008)
  rows.append(dict(time=t.isoformat(),open=o,high=h,low=l,close=p,volume=rng.randrange(1000,900000)))
 bars=clean_bars(rows)
 if frame=='5Y':
  weeks={}
  for b in bars:
   d=datetime.fromisoformat(b['session']).date(); key=d.isocalendar()[:2]
   if key not in weeks: weeks[key]=dict(b)
   else:
    w=weeks[key]; w.update(high=max(w['high'],b['high']),low=min(w['low'],b['low']),close=b['close'],volume=w['volume']+b['volume'],time=b['time'],session=b['session'])
  bars=list(weeks.values())
 return bars

def yahoo_history(s,frame):
 import yfinance as yf
 period,interval,_=FRAMES[frame]; t=yf.Ticker(s); df=t.history(period=period,interval=interval,auto_adjust=False,actions=True,timeout=8,raise_errors=True)
 rows=[]; actions=[]
 for idx,r in df.iterrows():
  rows.append(dict(time=idx.isoformat(),open=r.get('Open'),high=r.get('High'),low=r.get('Low'),close=r.get('Close'),volume=r.get('Volume')))
  for k in ('Dividends','Stock Splits'):
   v=number(r.get(k))
   if v: actions.append({'date':idx.isoformat(),'type':k,'value':v})
 return clean_bars(rows),actions

FIELDS={'pe':('trailingPE',1),'pb':('priceToBook',1),'eps':('trailingEps',1),'roe':('returnOnEquity',100),'debt_equity':('debtToEquity',.01),'revenue_growth':('revenueGrowth',100),'profit_growth':('earningsGrowth',100),'dividend_yield':('trailingAnnualDividendYield',100),'market_cap':('marketCap',1),'insider_holding':('heldPercentInsiders',100),'institution_holding':('heldPercentInstitutions',100),'target_mean':('targetMeanPrice',1),'target_low':('targetLowPrice',1),'target_high':('targetHighPrice',1),'analyst_count':('numberOfAnalystOpinions',1)}

def parse_info(info):
 out={}
 for k,(source,mult) in FIELDS.items():
  v=number(info.get(source)); out[k]=v*mult if v is not None else None
 return {**out,'roce':None,'promoter_holding':None}

def roce_from_statements(income,balance):
 # EBIT / average (total assets - current liabilities), matching annual period ends.
 dates=sorted(set(income.columns)&set(balance.columns),reverse=True)
 if len(dates)<2: return None
 current,previous=dates[:2]; ebit=number(income[current].get('EBIT'))
 capitals=[]
 for d in (current,previous):
  a=number(balance[d].get('TotalAssets')); l=number(balance[d].get('CurrentLiabilities'))
  if a is None or l is None or a-l<=0: return None
  capitals.append(a-l)
 return 100*ebit/(sum(capitals)/2) if ebit is not None else None

def yahoo_profile(s):
 import yfinance as yf
 t=yf.Ticker(s); notes=[]; info={}; quarters=[]; news=[]
 try: info=t.get_info() or {}
 except Exception: notes.append('Company snapshot unavailable.')
 try:
  df=t.get_income_stmt(freq='quarterly')
  for date in sorted(df.columns,reverse=True)[:8]:
   col=df[date]; quarters.append({'period':str(date)[:10],'revenue':number(col.get('TotalRevenue')),'net_income':number(col.get('NetIncome')),'eps':number(col.get('DilutedEPS'))})
 except Exception: notes.append('Quarterly statements unavailable.')
 try:
  for item in t.get_news(count=10):
   c=item.get('content',item); url=(c.get('canonicalUrl') or {}).get('url') or c.get('link'); title=c.get('title')
   if isinstance(title,str) and isinstance(url,str) and url.startswith('https://'):
    news.append({'title':title,'url':url,'published':c.get('pubDate'),'publisher':(c.get('provider') or {}).get('displayName') or c.get('publisher'),'sentiment':None})
 except Exception: notes.append('Company headlines unavailable.')
 metrics=parse_info(info)
 if info.get('sector') not in (None,'Financial Services','Financials'):
  try: metrics['roce']=roce_from_statements(t.get_income_stmt(freq='yearly'),t.get_balance_sheet(freq='yearly'))
  except Exception: notes.append('ROCE inputs unavailable.')
 return {'name':info.get('longName') or info.get('shortName') or s,'sector':info.get('sector'),'currency':info.get('financialCurrency') or info.get('currency'),'metrics':metrics,'quarters':quarters,'news':news,'notes':notes,'source':'Yahoo Finance via yfinance (unverified freshness)','retrieved_at':datetime.now(timezone.utc).isoformat()}

class Research:
 def __init__(self): self.cache=OrderedDict(); self.lock=asyncio.Lock(); self.slots=asyncio.Semaphore(2)
 async def cached(self,key,fn,ttl):
  # Serialize misses to prevent duplicate upstream work; bound cache size and concurrency.
  async with self.lock:
   if key in self.cache and self.cache[key][0]>time.monotonic(): return self.cache[key][1]
   async with self.slots:
    result=await asyncio.to_thread(fn)
   self.cache[key]=(time.monotonic()+ttl,result); self.cache.move_to_end(key)
   while len(self.cache)>64: self.cache.popitem(last=False)
   return result

def make_history(s,frame,bars,source,quality,actions,notes):
 intraday=frame in ('1m','5m','15m','1h'); all_ind=indicators(bars,intraday); n=FRAMES[frame][2]; visible=bars[-n:]; series={k:v[-n:] for k,v in all_ind.items()}; latest={k:v[-1] if v else None for k,v in series.items()}
 summary=[]
 if visible:
  c=visible[-1]['close']; sma=latest['sma50']; rsi=latest['rsi']; atr=latest['atr']
  if sma is not None: summary.append('The last bar closed '+('above' if c>sma else 'below' if c<sma else 'at')+' its 50-bar average. This describes trend, not a forecast.')
  if rsi is not None: summary.append('RSI is '+('above 70 (strong recent gains)' if rsi>70 else 'below 30 (strong recent losses)' if rsi<30 else 'between 30 and 70 (middle range)')+'. It does not predict reversals by itself.')
  if atr is not None: summary.append(f'Typical recent bar range (ATR) is ₹{atr:.2f}; price can move more than this.')
 return dict(symbol=s,name=(metadata(s) or {}).get('name',s),frame=frame,interval=FRAMES[frame][1],source=source,quality=quality,bars=visible,series=series,latest=latest,actions=actions,notes=notes,summary=summary,asof=visible[-1]['time'] if visible and quality!='demo' else None,warmup_bars=len(bars)-len(visible))

@router.get('/search')
async def search(q:str=Query('',max_length=60)):
 term=q.strip().lower(); return [{'symbol':m['symbol'],'name':m['name'],'sector':m['sector']} for m in CAT.values() if m['group']=='Stocks' and (term in (m['name']+' '+m['symbol']).lower())][:15]

@router.get('/history/{ticker}')
async def history(ticker:str,request:Request,frame:str='1Y'):
 s=symbol(ticker)
 if frame not in FRAMES: raise HTTPException(422,'Unsupported timeframe')
 if request.app.state.market.public:
  try:
   bars,actions=await request.app.state.research.cached(('bars',s,frame),lambda:yahoo_history(s,frame),300)
   if bars: return make_history(s,frame,bars,'Yahoo Finance via yfinance','public',actions,['Provider OHLC, not dividend-adjusted; split conventions depend on provider. Latest bar may be incomplete; latency unknown.'])
  except Exception as e: log.warning('Research history failed (%s)',type(e).__name__)
  raise HTTPException(503,'Public history unavailable or symbol not found. No synthetic substitution in public mode.')
 if not metadata(s): raise HTTPException(404,'Demo only supports catalog equities. Enable public data to research other NSE/BSE symbols.')
 return make_history(s,frame,demo_bars(s,frame),'Synthetic example','demo',[],['Fictional historical candles; not exchange sessions or actual company prices.'])

@router.get('/profile/{ticker}')
async def profile(ticker:str,request:Request):
 s=symbol(ticker); meta=metadata(s)
 if request.app.state.market.public:
  try: return await request.app.state.research.cached(('profile',s),lambda:yahoo_profile(s),3600)
  except Exception as e: log.warning('Research profile failed (%s)',type(e).__name__); raise HTTPException(503,'Company profile unavailable.')
 if not meta: raise HTTPException(404,'Unknown demo equity')
 return {'name':meta['name'],'sector':meta['sector'],'currency':'INR','metrics':parse_info({}),'quarters':[],'news':[],'notes':['Demo mode: actual company accounts, analyst estimates and headlines are not simulated.'],'source':'Unavailable in demo','retrieved_at':None}

@router.get('/peers/{ticker}')
async def peers(ticker:str,request:Request):
 s=symbol(ticker); meta=metadata(s); candidates=[m for m in CAT.values() if meta and m['group']=='Stocks' and m['sector']==meta['sector'] and m['symbol']!=s][:3]
 rows=[]
 for m in candidates:
  metrics=parse_info({}); source='Unavailable in demo'
  if request.app.state.market.public:
   try:
    p=await request.app.state.research.cached(('profile',m['symbol']),lambda:yahoo_profile(m['symbol']),3600); metrics=p['metrics']; source=p['source']
   except Exception: source='Unavailable'
  rows.append({'symbol':m['symbol'],'name':m['name'],'metrics':metrics,'source':source})
 return {'peers':rows,'note':'Same sector in tracked catalog only; not a complete peer universe. Valuation and accounting comparability are not guaranteed.'}
