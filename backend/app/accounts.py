"""Invite-only accounts, opaque revocable sessions; optional Postgres and Redis.
Personal ledgers/vaults stay on a persistent per-user filesystem, not Postgres.
"""
import os, time, hashlib, secrets, sqlite3, re, threading
from contextlib import contextmanager
from pathlib import Path
from collections import OrderedDict
from types import SimpleNamespace
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

COOKIE='mc_session'
TTL=12*3600

def enabled(): return os.getenv('ENABLE_ACCOUNTS','false').lower()=='true'
def public(): return os.getenv('PUBLIC_DEPLOYMENT','false').lower()=='true'
def hashed(s): return hashlib.sha256(s.encode()).hexdigest()
def password_hash(password,salt): return hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=32768,r=8,p=1,maxmem=64*1024*1024).hex()
class Accounts:
    def __init__(self,root):
        self.root=Path(root); self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.dsn=os.getenv('DATABASE_URL',''); self.db=self.root/'accounts.sqlite3'; self.redis=None; self.lock=threading.RLock(); self.rates=OrderedDict()
        if self.dsn:
            import psycopg
            self.pg=psycopg
        if os.getenv('REDIS_URL'):
            import redis
            self.redis=redis.Redis.from_url(os.environ['REDIS_URL'],socket_timeout=3,socket_connect_timeout=3); self.redis.ping()
        with self.connect() as c:
            c.execute('CREATE TABLE IF NOT EXISTS mc_users (id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, salt TEXT NOT NULL, secret TEXT NOT NULL)')
            c.execute('CREATE TABLE IF NOT EXISTS mc_preferences (uid TEXT PRIMARY KEY REFERENCES mc_users(id), news INTEGER NOT NULL, prices INTEGER NOT NULL, external INTEGER NOT NULL)')
            c.execute('CREATE TABLE IF NOT EXISTS mc_sessions (token TEXT PRIMARY KEY, uid TEXT NOT NULL REFERENCES mc_users(id), expires BIGINT NOT NULL)')
        if not self.dsn: os.chmod(self.db,0o600)
    @contextmanager
    def connect(self):
        c=self.pg.connect(self.dsn,connect_timeout=5) if self.dsn else sqlite3.connect(self.db,timeout=10)
        class Adapter:
            def execute(_,sql,args=()): return c.execute(sql.replace('?', '%s') if self.dsn else sql,args)
        try:
            yield Adapter(); c.commit()
        except BaseException: c.rollback(); raise
        finally: c.close()
    def bootstrap(self):
        email=os.getenv('BOOTSTRAP_EMAIL','').strip().lower(); salt=os.getenv('BOOTSTRAP_SALT',''); secret=os.getenv('BOOTSTRAP_HASH','')
        if not any((email,salt,secret)): return
        if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email) or len(email)>254 or not re.fullmatch('[a-f0-9]{32}',salt) or not re.fullmatch('[a-f0-9]{128}',secret): raise RuntimeError('Invalid bootstrap account settings')
        with self.connect() as c:
            c.execute('INSERT INTO mc_users VALUES(?,?,?,?) ON CONFLICT(email) DO NOTHING',(secrets.token_hex(16),email,salt,secret))
    def create(self,email,password):
        email=email.strip().lower()
        if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email) or len(email)>254 or not 12<=len(password)<=128: raise ValueError('Valid email and password of 12–128 characters required')
        uid=secrets.token_hex(16); salt=secrets.token_hex(16); secret=password_hash(password,salt)
        with self.connect() as c: c.execute('INSERT INTO mc_users VALUES(?,?,?,?)',(uid,email,salt,secret))
        return uid
    def find_user(self,email):
        with self.connect() as c: return c.execute('SELECT id,email FROM mc_users WHERE email=?',(email.strip().lower(),)).fetchone()
    def authenticate(self,email,password):
        with self.connect() as c: row=c.execute('SELECT id,salt,secret FROM mc_users WHERE email=?',(email.strip().lower(),)).fetchone()
        candidate=password_hash(password,row[1] if row else '0'*32)
        if not row or not secrets.compare_digest(candidate,row[2]): return None
        token=secrets.token_urlsafe(32)
        with self.connect() as c:
            c.execute('DELETE FROM mc_sessions WHERE expires<=?',(int(time.time()),)); c.execute('INSERT INTO mc_sessions VALUES(?,?,?)',(hashed(token),row[0],int(time.time())+TTL))
        return token
    def lookup(self,token):
        if not token or len(token)>128: return None
        with self.connect() as c: return c.execute('SELECT u.id,u.email FROM mc_sessions s JOIN mc_users u ON u.id=s.uid WHERE s.token=? AND s.expires>?',(hashed(token),int(time.time()))).fetchone()
    def logout(self,token):
        if token:
            with self.connect() as c: c.execute('DELETE FROM mc_sessions WHERE token=?',(hashed(token),))
    def allow(self,key,maximum=120):
        bucket=int(time.time())//60; key='mc:rate:'+hashed(key)+':'+str(bucket)
        if self.redis:
            # Atomic counter + TTL; failure is surfaced, never silently bypassed.
            n=self.redis.eval("local n=redis.call('INCR',KEYS[1]); if n==1 then redis.call('EXPIRE',KEYS[1],120) end; return n",1,key); return n<=maximum
        with self.lock:
            n=self.rates.get(key,0)+1; self.rates[key]=n; self.rates.move_to_end(key)
            while len(self.rates)>10000: self.rates.popitem(last=False)
            return n<=maximum
    def preferences(self,uid):
        with self.connect() as c: row=c.execute('SELECT news,prices,external FROM mc_preferences WHERE uid=?',(uid,)).fetchone()
        return dict(zip(('news','prices','external'),map(bool,row or (0,0,0))))
    def set_preferences(self,uid,values):
        with self.connect() as c: c.execute('INSERT INTO mc_preferences VALUES(?,?,?,?) ON CONFLICT(uid) DO UPDATE SET news=excluded.news,prices=excluded.prices,external=excluded.external',(uid,int(values['news']),int(values['prices']),int(values['external'])))
    def opted(self):
        with self.connect() as c:return c.execute('SELECT u.id,u.email,p.news,p.prices FROM mc_preferences p JOIN mc_users u ON u.id=p.uid WHERE p.news=1 OR p.prices=1 ORDER BY u.id').fetchall()
    def status(self): return {'accounts':'postgresql' if self.dsn else 'sqlite','rate_limit':'redis' if self.redis else 'process','personal_storage':'encrypted PostgreSQL snapshots' if os.getenv('DURABLE_SQLITE','false').lower()=='true' else 'per-account SQLite on persistent volume'}
class Preferences(BaseModel):
    news:bool=False; prices:bool=False; external:bool=False
class Login(BaseModel):
    email:str=Field(max_length=254); password:str=Field(min_length=1,max_length=128)
router=APIRouter(prefix='/api/auth')
@router.get('/me')
def me(request:Request):
    user=getattr(request.state,'account',None)
    return {'enabled':enabled(),'authenticated':bool(user),'email':user[1] if user else None}
@router.post('/login')
def login(body:Login,request:Request):
    if not enabled(): raise HTTPException(404,'Accounts disabled')
    a=request.app.state.accounts
    if not a.allow('login:'+str(request.client.host),8) or not a.allow('email:'+body.email.strip().lower(),5): raise HTTPException(429,'Too many login attempts')
    token=a.authenticate(body.email,body.password)
    if not token: raise HTTPException(401,'Invalid email or password')
    response=JSONResponse({'ok':True}); response.set_cookie(COOKIE,token,max_age=TTL,httponly=True,secure=public(),samesite='strict',path='/'); return response
@router.post('/logout')
def logout(request:Request):
    if enabled(): request.app.state.accounts.logout(request.cookies.get(COOKIE))
    response=JSONResponse({'ok':True}); response.delete_cookie(COOKIE,path='/',secure=public(),httponly=True,samesite='strict'); return response

@router.get('/preferences')
def preferences(request:Request):
    user=getattr(request.state,'account',None)
    if not user:raise HTTPException(401,'Sign in required')
    return request.app.state.accounts.preferences(user[0])
@router.put('/preferences')
def update_preferences(body:Preferences,request:Request):
    user=getattr(request.state,'account',None)
    if not user:raise HTTPException(401,'Sign in required')
    a=request.app.state.accounts;a.set_preferences(user[0],body.model_dump());return a.preferences(user[0])

async def account_jobs(app):
    import asyncio,logging
    from .portfolio_routes import refresh
    log=logging.getLogger(__name__);last_news={}
    while True:
        try:
            rows=await asyncio.to_thread(app.state.accounts.opted)
            for uid,email,news,prices in rows:
                try:
                    state=account_state(app,(uid,email));now=time.monotonic()
                    if news and os.getenv('ENABLE_NEWS_SCHEDULER','false').lower()=='true' and now-last_news.get(uid,-1e10)>=max(300,int(os.getenv('NEWS_REFRESH_SECONDS','900'))):
                        last_news[uid]=now;await state.intelligence.refresh()
                    if prices and os.getenv('ENABLE_PRICE_ALERT_SCHEDULER','false').lower()=='true':await refresh(SimpleNamespace(state=state))
                except Exception as exc:log.warning('Account refresh failed (%s)',type(exc).__name__)
        except Exception as exc:log.warning('Account scheduler failed (%s)',type(exc).__name__)
        await asyncio.sleep(max(60,int(os.getenv('PRICE_ALERT_SECONDS','120'))))

def account_state(app,user):
    uid=user[0]
    if not re.fullmatch('[a-f0-9]{32}',uid): raise ValueError('Invalid account ID')
    # One process; bounded cache of service instances. Each vault/ledger has its own directory.
    cache=app.state.account_cache
    if uid not in cache:
        from .main import Market
        from .settings import Vault
        from .portfolio import Portfolio
        from .intelligence import Intelligence
        v=Vault(app.state.accounts.root/'users'/uid,env_fallback=False)
        v.external_opt_in=lambda:app.state.accounts.preferences(uid)['external']
        cache[uid]=SimpleNamespace(vault=v,market=Market(v),portfolio=Portfolio(v.path),intelligence=Intelligence(v),research=app.state.research,accounts=app.state.accounts)
    cache.move_to_end(uid)
    while len(cache)>64: cache.popitem(last=False)
    return cache[uid]
