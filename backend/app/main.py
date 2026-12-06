import asyncio, os, time, secrets, logging
from collections import defaultdict,deque,OrderedDict
from types import SimpleNamespace
from starlette.responses import RedirectResponse
from . import durable
from .accounts import Accounts, enabled, public, COOKIE, account_state, account_jobs, router as auth_router
from datetime import datetime,timezone
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect, Depends
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field
from dotenv import load_dotenv
import httpx
from .catalog import CAT
from .research import Research, router as research_router
from .calendar import session
from .performance import router as performance_router
from .advisor import router as advisor_router
from .intelligence import Intelligence
from .news_routes import router as news_router
from .portfolio import Portfolio
from .portfolio_routes import router as portfolio_router, loop as portfolio_loop
from .settings import Vault,PROVIDERS
from .providers import demo,broker,twelve,yahoo_sync,test_provider
ROOT=Path(__file__).resolve().parents[2]; load_dotenv(ROOT/'.env')
log=logging.getLogger('market_compass')
# Provider query strings can contain API keys; do not log request URLs.
logging.getLogger('httpx').setLevel(logging.WARNING)
logging.getLogger('httpcore').setLevel(logging.WARNING)
class Market:
 def __init__(self,vault):
    self.vault=vault; self.lock=asyncio.Lock(); self.cache=None; self.until=0
    self.public=os.getenv('ENABLE_PUBLIC_DATA','false').lower()=='true'; self.public_cache={}; self.public_until=0
 async def snapshot(self):
    async with self.lock:
      if self.cache and time.monotonic()<self.until: return self.cache
      actual={}; notes=[]
      async with httpx.AsyncClient(timeout=7,follow_redirects=False) as client:
        async def run(label,fn):
          try: return await fn()
          except Exception as e: log.warning('%s fetch failed (%s)',label,type(e).__name__); notes.append(label+' unavailable'); return {}
        results=await asyncio.gather(run('Zerodha',lambda:broker(client,self.vault,'zerodha')),run('Upstox',lambda:broker(client,self.vault,'upstox')),run('Twelve Data',lambda:twelve(client,self.vault)))
        for result in reversed(results): actual.update(result)
      if self.public:
        if time.monotonic()>=self.public_until:
          self.public_until=time.monotonic()+900
          try: self.public_cache=await asyncio.wait_for(asyncio.to_thread(yahoo_sync,list(CAT)),timeout=25)
          except Exception as e: log.warning('Public data unavailable (%s)',type(e).__name__); notes.append('Public data unavailable')
        for id,q in self.public_cache.items(): actual.setdefault(id,q)
      quotes=[actual.get(id) or demo(id) for id in CAT]
      mode='demo' if not actual else 'mixed' if len(actual)<len(CAT) else 'provider'
      # Never mix synthetic and observed prices in market aggregates.
      stocks=[q for q in quotes if q['group']=='Stocks' and (q['quality']=='demo')==(mode=='demo') and q['change_pct'] is not None]
      # Only use like-for-like source and session for breadth; provider timestamps can differ.
      if mode!='demo' and stocks:
        buckets=defaultdict(list)
        for q in stocks: buckets[(q['source'],q.get('session_date') or (q['asof'] or '')[:10])].append(q)
        stocks=max(buckets.values(),key=len)
      up=sum(q['change_pct']>0 for q in stocks); down=sum(q['change_pct']<0 for q in stocks)
      sectors=defaultdict(list)
      for q in stocks: sectors[q['sector']].append(q['change_pct'])
      self.cache={'mode':mode,'generated_at':datetime.now(timezone.utc).isoformat(),'quotes':quotes,'notes':notes,'public_enabled':self.public,'breadth':{'up':up,'down':down,'flat':len(stocks)-up-down,'count':len(stocks),'universe':sum(x['group']=='Stocks' for x in CAT.values()),'source':stocks[0]['source'] if stocks else None},'leaders':{'gainers':sorted([q for q in stocks if q['change_pct']>0],key=lambda q:-q['change_pct'])[:5],'losers':sorted([q for q in stocks if q['change_pct']<0],key=lambda q:q['change_pct'])[:5],'active':sorted([q for q in stocks if q['volume'] is not None],key=lambda q:-q['volume'])[:5]},'sectors':[{'name':k,'change_pct':round(sum(v)/len(v),2),'count':len(v)} for k,v in sectors.items()]}
      self.until=time.monotonic()+max(30,int(os.getenv('QUOTE_CACHE_SECONDS','60'))); return self.cache
 def invalidate(self): self.until=0; self.public_until=0
@asynccontextmanager
async def lifespan(app):
 if public() and (not enabled() or not os.getenv("VAULT_KEY") or not os.getenv("PUBLIC_ORIGIN", "").startswith("https://")): raise RuntimeError("Public hosting requires accounts, VAULT_KEY and HTTPS PUBLIC_ORIGIN")
 if os.getenv('FREE_HOSTING','false').lower()=='true' and (not public() or not durable.enabled() or not os.getenv('DATABASE_URL')): raise RuntimeError('Free hosting requires authenticated public mode and durable PostgreSQL storage')
 durable.prepare()
 app.state.vault=Vault(os.getenv('DATA_DIR',str(ROOT/'data'))); app.state.market=Market(app.state.vault); app.state.research=Research()
 app.state.intelligence=Intelligence(app.state.vault)
 app.state.portfolio=Portfolio(app.state.vault.path)
 app.state.accounts=Accounts(app.state.vault.path) if enabled() else None
 if app.state.accounts: app.state.accounts.bootstrap()
 app.state.account_cache=OrderedDict()
 price_task=asyncio.create_task(portfolio_loop(app)) if not enabled() and os.getenv("ENABLE_PRICE_ALERT_SCHEDULER","false").lower()=="true" else None
 task=asyncio.create_task(app.state.intelligence.loop()) if not enabled() and os.getenv("ENABLE_NEWS_SCHEDULER","false").lower()=="true" else None
 account_task=asyncio.create_task(account_jobs(app)) if enabled() and (os.getenv('ENABLE_NEWS_SCHEDULER','false').lower()=='true' or os.getenv('ENABLE_PRICE_ALERT_SCHEDULER','false').lower()=='true') else None
 try: yield
 finally:
    for job in (task,price_task,account_task):
      if job:
        job.cancel()
        try: await job
        except asyncio.CancelledError: pass
app=FastAPI(title='Market Compass',version='0.7.0',lifespan=lifespan,docs_url='/api/docs',openapi_url='/api/openapi.json',redoc_url=None)
limits=defaultdict(deque)
@app.exception_handler(RequestValidationError)
async def validation_error(request,exc):
 # FastAPI's default error payload includes submitted input. Never echo credentials.
 return JSONResponse({'detail':'Invalid request fields','fields':[{'location':list(e['loc']),'type':e['type']} for e in exc.errors()]},422)

@app.middleware('http')
async def guard(request:Request,call_next):
 if enabled():
    original=request.app
    try:
      user=await asyncio.to_thread(original.state.accounts.lookup,request.cookies.get(COOKIE))
      request.state.account=user
      path=request.url.path
      if path in ('/','/index.html') and not user: return RedirectResponse('/login.html',303,headers={'Cache-Control':'no-store'})
      if path.startswith('/api/') and path not in ('/api/health','/api/auth/me','/api/auth/login','/api/auth/logout') and not user: return JSONResponse({'detail':'Sign in required'},401,headers={'Cache-Control':'no-store'})
      if path.startswith('/api/') and not await asyncio.to_thread(original.state.accounts.allow,'api:'+(user[0] if user else str(request.client.host))): return JSONResponse({'detail':'Rate limit exceeded'},429)
      if user: request.scope['app']=SimpleNamespace(state=account_state(original,user))
    except Exception as e:
      log.warning('Account service unavailable (%s)',type(e).__name__); return JSONResponse({'detail':'Account service unavailable'},503)
 if request.url.path.startswith('/api/'):
    if not enabled():
      now=time.monotonic(); key=request.client.host if request.client else 'unknown'; q=limits[key]
      while q and q[0]<now-60: q.popleft()
      if len(q)>=120: return JSONResponse({'detail':'Rate limit exceeded'},429)
      q.append(now)
      if len(limits)>10000:
        for k in list(limits)[:1000]:
          if not limits[k] or limits[k][-1]<now-60: limits.pop(k,None)
    if request.method not in ('GET','HEAD','OPTIONS'):
      origin=request.headers.get('origin'); host=request.headers.get('host')
      allowed={f'http://{host}',f'https://{host}'}
      if public(): allowed={os.environ['PUBLIC_ORIGIN'].rstrip('/')}
      elif os.getenv('PUBLIC_ORIGIN'): allowed.add(os.environ['PUBLIC_ORIGIN'].rstrip('/'))
      if (enabled() and not origin) or (origin and origin not in allowed): return JSONResponse({'detail':'Cross-origin mutation denied'},403)
      if enabled() and request.headers.get('sec-fetch-site') == 'cross-site': return JSONResponse({'detail':'Cross-site mutation denied'},403)
      if enabled() and request.headers.get('transfer-encoding'): return JSONResponse({'detail':'Chunked mutation bodies not supported'},411)
      if enabled() and request.headers.get('content-type','').startswith('application/json') and not request.headers.get('content-length'): return JSONResponse({'detail':'Content-Length required for JSON'},411)
      if not request.headers.get('content-length','0').isdigit(): return JSONResponse({'detail':'Invalid content length'},400)
      if int(request.headers.get('content-length','0') or 0)>16384: return JSONResponse({'detail':'Request too large'},413)
 response=await call_next(request); response.headers['X-Content-Type-Options']='nosniff'; response.headers['Referrer-Policy']='no-referrer'; response.headers['X-Frame-Options']='DENY'; response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self' ws: wss:; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
 if request.url.path.startswith('/api/') or enabled(): response.headers['Cache-Control']='no-store'
 if public(): response.headers['Strict-Transport-Security']='max-age=31536000'
 return response
def admin(request:Request):
 if getattr(request.state,'account',None): return request.app.state.vault
 token=os.getenv('ADMIN_TOKEN','')
 if token and not secrets.compare_digest(request.headers.get('x-admin-token',''),token): raise HTTPException(401,'Settings admin token required')
 if not token and os.getenv('PUBLIC_DEPLOYMENT','false').lower()=='true': raise HTTPException(503,'Settings disabled until ADMIN_TOKEN configured')
 return request.app.state.vault
class Credentials(BaseModel):
 values:dict[str,str]=Field(max_length=8)
@app.get('/api/health')
async def health(): return {'status':'ok','version':'0.7.0','phase':7}
@app.get('/api/ready')
def ready(request:Request):
 a=request.app.state.accounts
 if not a:return {'status':'ready','mode':'local_single_owner'}
 try:
   with a.connect() as c: c.execute('SELECT 1').fetchone()
   if a.redis: a.redis.ping()
   return {'status':'ready',**a.status()}
 except Exception: return JSONResponse({'status':'unavailable'},503)
@app.get('/api/session')
async def market_session(): return session()
@app.get('/api/overview')
async def overview(request:Request): return await request.app.state.market.snapshot()
@app.get('/api/settings')
async def settings(vault=Depends(admin)): return {'providers':vault.status()}
@app.put('/api/settings/{provider}')
async def save(provider:str,body:Credentials,request:Request,vault=Depends(admin)):
 if provider not in PROVIDERS: raise HTTPException(404,'Unknown provider')
 if not body.values or not set(body.values)<=set(PROVIDERS[provider][1]) or any(len(x)>4096 for x in body.values.values()): raise HTTPException(422,'Invalid credential fields')
 vault.save(body.values); request.app.state.market.invalidate(); return {'saved':True}
@app.post('/api/settings/{provider}/test')
async def test(provider:str,vault=Depends(admin)):
 if provider not in PROVIDERS: raise HTTPException(404,'Unknown provider')
 if PROVIDERS[provider][2].startswith('Planned'): return {'status':'unsupported','message':'Adapter planned; no connection attempted.'}
 if not all(vault.get(k) for k in PROVIDERS[provider][1]): return {'status':'missing','message':'Configure required credentials first.'}
 try:
    from .alerts import CHANNELS,send
    if provider in CHANNELS:
      await send(provider,vault,'',check=True)
      return {'status':'connected','message':'Credential endpoint accepted; no message sent.'}
    async with httpx.AsyncClient(timeout=8) as client: ok=await test_provider(client,vault,provider)
    return {'status':'connected' if ok else 'failed','message':'Provider returned expected data.' if ok else 'No expected data returned; check plan and credentials.'}
 except Exception as e:
    log.warning('Provider test failed: %s (%s)',provider,type(e).__name__); return {'status':'failed','message':'Provider request failed. Check credentials, entitlements, quota and network.'}
@app.websocket('/ws/market')
async def websocket(ws:WebSocket):
 origin=ws.headers.get('origin'); host=ws.headers.get('host')
 if origin and origin not in ({os.environ['PUBLIC_ORIGIN'].rstrip('/')} if public() else {f'http://{host}',f'https://{host}'}): await ws.close(code=1008); return
 root=ws.app; user=None
 if enabled():
    try: user=root.state.accounts.lookup(ws.cookies.get(COOKIE))
    except Exception: pass
    if not user: await ws.close(code=1008); return
    market=account_state(root,user).market
 else: market=root.state.market
 await ws.accept()
 try:
    while True:
      if enabled() and not root.state.accounts.lookup(ws.cookies.get(COOKIE)): await ws.close(code=1008); return
      await ws.send_json(await market.snapshot())
      try: await asyncio.wait_for(ws.receive_text(),timeout=30)
      except asyncio.TimeoutError: pass
 except (WebSocketDisconnect,RuntimeError): pass
app.include_router(auth_router)
app.include_router(research_router)
app.include_router(performance_router)
app.include_router(advisor_router)
app.include_router(news_router)
app.include_router(portfolio_router)
from .live_desk import router as live_desk_router
app.include_router(live_desk_router)
app.mount('/',StaticFiles(directory=ROOT/'frontend',html=True),name='frontend')
