from . import durable
import os, sqlite3, threading
from pathlib import Path
from cryptography.fernet import Fernet, InvalidToken
PROVIDERS={
 'zerodha':('Zerodha Kite Connect',['KITE_API_KEY','KITE_ACCESS_TOKEN'],'Indian market quotes'),
 'upstox':('Upstox',['UPSTOX_ACCESS_TOKEN'],'Indian index quotes'),
 'twelve':('Twelve Data',['TWELVE_DATA_API_KEY'],'Forex and crypto quotes'),
 'alpha':('Alpha Vantage',['ALPHA_VANTAGE_API_KEY'],'Connection test only'),
 'finnhub':('Finnhub',['FINNHUB_API_KEY'],'Market news ingestion; quote connection test'),
 'newsapi':('NewsAPI',['NEWSAPI_KEY'],'Financial news ingestion'),
 'gnews':('GNews',['GNEWS_API_KEY'],'Financial news ingestion'),
 'fred':('FRED',['FRED_API_KEY'],'US release calendar'),
 'openai':('OpenAI',['OPENAI_API_KEY'],'Connection test only; explanations later'),
 'anthropic':('Anthropic',['ANTHROPIC_API_KEY'],'Connection test only; explanations later'),
 'angel':('Angel One SmartAPI',['ANGEL_API_KEY','ANGEL_ACCESS_TOKEN'],'Planned — adapter not implemented'),
 'dhan':('Dhan',['DHAN_CLIENT_ID','DHAN_ACCESS_TOKEN'],'Planned — adapter not implemented'),
 'polygon':('Polygon / Massive',['POLYGON_API_KEY'],'Planned — adapter not implemented'),
 'tradingeconomics':('Trading Economics',['TRADING_ECONOMICS_KEY'],'India and US calendar'),
 'reddit':('Reddit',['REDDIT_CLIENT_ID','REDDIT_CLIENT_SECRET'],'Planned — adapter not implemented'),
 'x':('X / Twitter',['X_BEARER_TOKEN'],'Planned — adapter not implemented'),
}
from .alerts import CHANNELS
for ch,keys in CHANNELS.items(): PROVIDERS[ch]=(ch.title()+' alerts',keys,'Credential check only; delivery opt-in via .env')
class Vault:
 def __init__(self,path,env_fallback=True):
    self.env_fallback=env_fallback
    self.path=Path(path); self.path.mkdir(parents=True,exist_ok=True,mode=0o700); self.lock=threading.RLock()
    key=os.getenv('VAULT_KEY'); keypath=self.path/'vault.key'
    if not key:
      if not keypath.exists():
        try:
          with os.fdopen(os.open(keypath,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as f: f.write(Fernet.generate_key())
        except FileExistsError: pass
      key=keypath.read_bytes()
    self.fernet=Fernet(key); self.db=self.path/'settings.sqlite3'
    with self.connect() as c: c.execute('CREATE TABLE IF NOT EXISTS credentials (name TEXT PRIMARY KEY, value BLOB NOT NULL)')
    durable.protect(self.db)
 def connect(self): return durable.connect(self.db)
 def get(self,name):
    with self.lock,self.connect() as c: row=c.execute('SELECT value FROM credentials WHERE name=?',(name,)).fetchone()
    if row:
      try: return self.fernet.decrypt(row[0]).decode()
      except InvalidToken: return ''
    return os.getenv(name,'') if self.env_fallback else ''
 def save(self,values):
    with self.lock,self.connect() as c:
      for name,value in values.items():
        if value: c.execute('INSERT OR REPLACE INTO credentials VALUES (?,?)',(name,self.fernet.encrypt(value.encode())))
        else: c.execute('DELETE FROM credentials WHERE name=?',(name,))
 def status(self):
    return [{'id':p,'name':n,'fields':[{'name':k,'configured':bool(self.get(k))} for k in keys],'scope':scope,'implemented':not scope.startswith('Planned')} for p,(n,keys,scope) in PROVIDERS.items()]
