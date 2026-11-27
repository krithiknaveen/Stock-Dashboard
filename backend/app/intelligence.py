"""Source-labelled news, economic releases and conservative event-risk checks."""
from . import durable
import asyncio, hashlib, json, logging, os, re, sqlite3
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
from defusedxml import ElementTree
import httpx
from .catalog import CAT
from .calendar import IST

UTC=timezone.utc
log=logging.getLogger(__name__)
RSS={'ET markets':('https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms','India'), 'Federal Reserve':('https://www.federalreserve.gov/feeds/press_all.xml','Global')}
SOURCES={'NewsAPI':'Mixed','GNews':'Mixed','Finnhub':'Global',**{k:v[1] for k,v in RSS.items()}}
LINKS={'Federal Reserve':'https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm','RBI':'https://www.rbi.org.in/','India statistics':'https://www.mospi.gov.in/','SEBI':'https://www.sebi.gov.in/','NSE filings':'https://www.nseindia.com/companies-listing/corporate-filings-announcements','FRED':'https://fred.stlouisfed.org/releases/calendar'}

def utcnow(): return datetime.now(UTC)
def stamp(v):
    try:
        if isinstance(v,(float,int)): d=datetime.fromtimestamp(v,UTC)
        else:
            try: d=datetime.fromisoformat(str(v).replace('Z','+00:00'))
            except ValueError: d=parsedate_to_datetime(str(v))
        return d.astimezone(UTC) if d.tzinfo else None
    except (TypeError,ValueError,OverflowError,OSError): return None

def safeurl(v):
    try:
        p=urlsplit(str(v));
        if p.scheme not in ('http','https') or not p.hostname or p.username or p.password: return None
        return urlunsplit((p.scheme,p.netloc,p.path,urlencode([(k,x) for k,x in parse_qsl(p.query) if not k.lower().startswith('utm_') and k.lower() not in ('gclid','fbclid')]),''))
    except ValueError: return None

def digest(s): return hashlib.sha256(s.encode()).hexdigest()
def text(v,n=350): return ' '.join(str(v or '').split())[:n]
def match(s,terms): return any(re.search(r'(?<!\w)'+re.escape(t)+r'(?!\w)',s,re.I) for t in terms)
RULES=[('Monetary policy',('rate decision','rate hike','rate cut','repo rate','fomc','monetary policy','federal reserve','central bank'),['Banking','IT'],'Interest rates can affect borrowing costs and valuations.'),('Geopolitics',('war','sanctions','military conflict','invasion','shipping disruption','tariffs','ceasefire'),['Energy','Industrials','IT','Metals'],'Trade or supply disruption can change costs and risk appetite.'),('Commodities',('crude oil','brent','opec','natural gas','gold prices','copper','steel prices'),['Energy','Auto','Metals'],'Commodity moves can affect input costs and producer revenue.'),('Macro data',('inflation','consumer price index','gdp','jobs report','unemployment','budget'),['Banking','Consumer','IT'],'Economic releases can change rate and demand expectations.'),('Company event',('earnings','quarterly results','profit warning','fraud','insolvency','default','regulatory action'),[],'Company-specific events may change earnings or perceived risk.')]
HIGH=('rate decision','rate hike','rate cut','repo rate','fomc','war','sanctions','military conflict','invasion','shipping disruption','tariffs','opec','inflation','gdp','budget','profit warning','fraud','insolvency','default','regulatory action')
ALIASES={'RELIANCE':['Reliance Industries','RIL'],'TCS':['Tata Consultancy Services','TCS'],'INFY':['Infosys'],'HDFCBANK':['HDFC Bank'],'ICICIBANK':['ICICI Bank'],'SBIN':['State Bank of India','SBI'],'ITC':['ITC Ltd'],'HINDUNILVR':['Hindustan Unilever','HUL'],'SUNPHARMA':['Sun Pharma','Sun Pharmaceutical'],'MARUTI':['Maruti Suzuki'],'LT':['Larsen & Toubro','Larsen and Toubro'],'NTPC':['NTPC'],'BHARTIARTL':['Bharti Airtel'],'TATASTEEL':['Tata Steel']}
def tags(title):
    stocks=[CAT[k]['symbol'] for k,a in ALIASES.items() if match(title,a)]
    sectors={CAT[k]['sector'] for k in ALIASES if CAT[k]['symbol'] in stocks}; topics=[]; explanations=[]
    for topic,terms,sec,why in RULES:
        if match(title,terms): topics.append(topic); sectors.update(sec); explanations.append(why)
    return {'stocks':stocks,'sectors':sorted(sectors),'topics':topics,'impact':'high attention' if match(title,HIGH) else 'watch' if topics or stocks else 'unclassified','why':explanations,'tag_method':'Headline keyword heuristic; not confirmed exposure or a price forecast.'}

def article(title,url,published,publisher,source,now):
    t=text(title); u=safeurl(url); d=stamp(published)
    if not t or t=='[Removed]' or not u or not d or d>now+timedelta(minutes=5): return None
    return {'id':digest(u),'title_key':digest(re.sub(r'\W+',' ',t.casefold()).strip()),'title':t,'url':u,'published':d.isoformat(),'publisher':text(publisher,100) or source,'source':source,'region':SOURCES[source],'retrieved_at':now.isoformat(),**tags(t),'sentiment':None}

def rss_rows(raw,source,now):
    root=ElementTree.fromstring(raw)
    if root.tag.rsplit('}',1)[-1] not in ('rss','feed','RDF'): raise ValueError('Not a feed')
    out=[]
    for item in root.iter():
        if item.tag.rsplit('}',1)[-1] not in ('item','entry'): continue
        fields={x.tag.rsplit('}',1)[-1]:x for x in item}
        def val(k): return fields[k].text if k in fields else None
        link=val('link') or (fields['link'].get('href') if 'link' in fields else None)
        a=article(val('title'),link,val('pubDate') or val('published') or val('updated') or val('date'),source,source,now)
        if a: out.append(a)
    return out[:50]

async def fetch(client,url,**kw):
    # Bounded streamed response, fixed endpoints, no redirects.
    async with client.stream('GET',url,**kw) as r:
        r.raise_for_status(); chunks=[]; n=0
        async for b in r.aiter_bytes():
            n+=len(b)
            if n>2_000_000: raise ValueError('Response too large')
            chunks.append(b)
        return b''.join(chunks)

async def news_source(client,vault,source,now):
    if source in RSS: return rss_rows(await fetch(client,RSS[source][0]),source,now)
    query='India OR stocks OR markets OR inflation OR oil OR tariffs'
    if source=='NewsAPI':
        raw=json.loads(await fetch(client,'https://newsapi.org/v2/everything',params={'q':query,'language':'en','sortBy':'publishedAt','pageSize':50,'from':(now-timedelta(days=2)).date().isoformat()},headers={'X-Api-Key':vault.get('NEWSAPI_KEY')}));
        if raw.get('status')!='ok': raise ValueError('Provider error')
        rows=raw['articles']
    elif source=='GNews':
        raw=json.loads(await fetch(client,'https://gnews.io/api/v4/search',params={'q':query,'lang':'en','max':10,'apikey':vault.get('GNEWS_API_KEY')})); rows=raw['articles']
    else:
        rows=json.loads(await fetch(client,'https://finnhub.io/api/v1/news',params={'category':'general'},headers={'X-Finnhub-Token':vault.get('FINNHUB_API_KEY')}))
    if not isinstance(rows,list): raise ValueError('Unexpected news format')
    out=[]
    for r in rows[:50]:
        if not isinstance(r,dict): continue
        pub=r.get('source'); pub=pub.get('name') if isinstance(pub,dict) else pub
        a=article(r.get('title') or r.get('headline'),r.get('url'),r.get('publishedAt') or r.get('datetime'),pub,source,now)
        if a: out.append(a)
    return out

class Sentiment:
    def __init__(self): self.pipe=None
    def __call__(self,titles):
        if not titles: return []
        if self.pipe is None:
            from transformers import pipeline
            path=os.getenv('FINBERT_MODEL_PATH','ProsusAI/finbert')
            # Operator downloads weights explicitly; no implicit network access.
            from transformers import AutoTokenizer, AutoModelForSequenceClassification
            tok=AutoTokenizer.from_pretrained(path,local_files_only=True,trust_remote_code=False)
            model=AutoModelForSequenceClassification.from_pretrained(path,local_files_only=True,trust_remote_code=False,use_safetensors=True)
            self.pipe=pipeline('text-classification',model=model,tokenizer=tok,device=-1)
        raw=self.pipe(titles,top_k=None,truncation=True,max_length=128,batch_size=8)
        return [sentiment_row(x) for x in raw]

def sentiment_row(scores):
    import math
    p={x['label'].lower():float(x['score']) for x in scores}
    if set(p)!={'positive','negative','neutral'} or any(not math.isfinite(v) or not 0<=v<=1 for v in p.values()) or abs(sum(p.values())-1)>.001: raise ValueError('Invalid FinBERT output')
    return {'label':max(p,key=p.get),'probabilities':p,'score':p['positive']-p['negative'],'model':'ProsusAI/finbert (configured local checkpoint)','evaluated_accuracy':None}

def calendar_row(r,source):
    title=text(r.get('Event') or r.get('release_name')); day=str(r.get('Date') or r.get('date') or '')[:10]
    try: datetime.strptime(day,'%Y-%m-%d')
    except ValueError: return None
    if not title: return None
    country=text(r.get('Country') or ('US' if source=='FRED' else ''),60)
    # Do not assume timezone for Trading Economics naive timestamps.
    at=stamp(r.get('Date')) if source!='FRED' else None
    return {'id':digest(source+country+day+title),'title':title,'date':day,'time':at.isoformat() if at else None,'country':country,'source':source,'url':safeurl(r.get('SourceURL')) or ('https://fred.stlouisfed.org/releases/calendar' if source=='FRED' else 'https://tradingeconomics.com/calendar'),'importance':str(r.get('Importance') or 'unknown'),'high_attention':str(r.get('Importance'))=='3' or tags(title)['impact']=='high attention','actual':text(r.get('Actual'),50) or None,'forecast':text(r.get('Forecast'),50) or None,'previous':text(r.get('Previous'),50) or None}

async def calendar_source(client,v,source,now):
    start=now.astimezone(IST).date(); end=start+timedelta(days=30)
    if source=='FRED':
        raw=json.loads(await fetch(client,'https://api.stlouisfed.org/fred/releases/dates',params={'api_key':v.get('FRED_API_KEY'),'file_type':'json','realtime_start':str(start),'realtime_end':str(end),'include_release_dates_with_no_data':'true','sort_order':'asc','limit':1000})); rows=raw['release_dates']
    else:
        rows=json.loads(await fetch(client,f'https://api.tradingeconomics.com/calendar/country/india,united%20states/{start}/{end}',params={'c':v.get('TRADING_ECONOMICS_KEY')}))
    if not isinstance(rows,list): raise ValueError('Invalid calendar')
    return [a for r in rows if isinstance(r,dict) and (a:=calendar_row(r,source)) and str(start)<=a['date']<=str(end)][:500]

class Store:
    def __init__(self,root):
        self.root=Path(root); self.root.mkdir(parents=True,exist_ok=True); self.db=self.root/'intelligence.sqlite3'
        with self.connect() as c: c.executescript('CREATE TABLE IF NOT EXISTS snapshots (source TEXT PRIMARY KEY, attempted TEXT, success TEXT, status TEXT, payload TEXT); CREATE TABLE IF NOT EXISTS notices (id TEXT PRIMARY KEY, created TEXT, kind TEXT, message TEXT, read INTEGER DEFAULT 0); CREATE TABLE IF NOT EXISTS delivery (notice TEXT, channel TEXT, state TEXT, PRIMARY KEY(notice,channel));')
        durable.protect(self.db)
    def connect(self): return durable.connect(self.db)
    def save(self,source,now,rows=None):
        with self.connect() as c:
            if rows is None: c.execute("INSERT INTO snapshots VALUES (?,?,NULL,'failed','[]') ON CONFLICT(source) DO UPDATE SET attempted=excluded.attempted,status='failed'",(source,now.isoformat()))
            else: c.execute('INSERT OR REPLACE INTO snapshots VALUES (?,?,?,?,?)',(source,now.isoformat(),now.isoformat(),'ok',json.dumps(rows,allow_nan=False)))
    def disable(self,source,now):
        with self.connect() as c: c.execute("UPDATE snapshots SET attempted=?,status='disabled' WHERE source=?",(now.isoformat(),source))
    def snapshot(self):
        with self.connect() as c: rows=c.execute('SELECT * FROM snapshots').fetchall()
        return {s:{'attempted':a,'success':b,'status':st,'rows':json.loads(p)} for s,a,b,st,p in rows}
    def notice(self,key,kind,message,now):
        with self.connect() as c: return bool(c.execute('INSERT OR IGNORE INTO notices(id,created,kind,message) VALUES(?,?,?,?)',(digest(key),now.isoformat(),kind,message)).rowcount)
    def notices(self):
        with self.connect() as c: return [dict(zip(('id','created','kind','message','read'),r)) for r in c.execute('SELECT * FROM notices ORDER BY created DESC LIMIT 100')]
    def read(self,key):
        with self.connect() as c: c.execute('UPDATE notices SET read=1 WHERE id=?',(key,))
    def claim(self,key,channel):
        with self.connect() as c: return bool(c.execute("INSERT OR IGNORE INTO delivery VALUES(?,?,'attempting')",(key,channel)).rowcount)
    def delivered(self,key,channel,status):
        with self.connect() as c: c.execute('UPDATE delivery SET state=? WHERE notice=? AND channel=?',(status,key,channel))
    def deliveries(self):
        with self.connect() as c: return [dict(zip(('notice','channel','state'),r)) for r in c.execute('SELECT * FROM delivery ORDER BY rowid DESC LIMIT 100')]

def lifecycle_notices(store,now):
    today=now.astimezone(IST).date().isoformat()
    for source,s in store.snapshot().items():
        if source in SOURCES or s['status']!='ok': continue
        for e in s['rows']:
            if e['date']==today and e['high_attention']:
                store.notice('calendar:'+e['id'],'calendar','Scheduled today (verify time): '+e['title']+' — '+e['source'],now)
    for path in sorted((store.root/'plans').glob('*.json')):
        if path.name.endswith('.outcome.json'): continue
        try:
            p=json.loads(path.read_text()); expiry=stamp(p['valid_until']); created=stamp(p['created']); symbol=p['symbol']
            if expiry and created and created<=now and timedelta(0)<=now-expiry<=timedelta(days=1):
                store.notice('plan-expiry:'+path.stem,'paper plan','Paper entry window expired: '+symbol+' ('+str(p['decision'])+'). Check scorecard; no order placed.',now)
        except (OSError,ValueError,TypeError,KeyError): continue

def view(store,now=None):
    now=now or utcnow(); snaps=store.snapshot(); articles=[]; events=[]; urls=set(); titles=set()
    for source,s in snaps.items():
        if source in SOURCES: articles.extend(s['rows'])
        else: events.extend(s['rows'])
    dedup=[]
    for a in sorted(articles,key=lambda x:x['published'],reverse=True):
        if a['id'] in urls or a['title_key'] in titles: continue
        urls.add(a['id']); titles.add(a['title_key']); dedup.append(a)
    return {'articles':dedup[:200],'events':sorted([e for e in events if now.astimezone(IST).date().isoformat()<=e['date']<=(now.astimezone(IST).date()+timedelta(days=30)).isoformat()],key=lambda x:x['date'])[:500],'sources':{s:{k:v for k,v in x.items() if k!='rows'} for s,x in snaps.items()},'official_links':LINKS,'risk':risk(store,now),'sentiment_accuracy':None,'generated_at':now.isoformat()}

def risk(store,now=None):
    now=now or utcnow(); snaps=store.snapshot(); reasons=[]; fresh=[]
    for s,x in snaps.items():
        t=stamp(x['success']); age=(now-t).total_seconds() if t else -1
        if x['status']=='ok' and 0<=age<=1800 and any(stamp(a['published']) and timedelta(0)<=now-stamp(a['published'])<=timedelta(hours=24) for a in x['rows'] if 'published' in a): fresh.append(s)
    if not any(SOURCES.get(s)=='India' for s in fresh) or not any(SOURCES.get(s)=='Global' for s in fresh): reasons.append('Missing fresh India and global news coverage; cannot clear event risk.')
    cal=snaps.get('Trading Economics',{}); t=stamp(cal.get('success'))
    if not t or not 0<=(now-t).total_seconds()<=86400 or cal.get('status')!='ok' or not {'india','united states'}<={e['country'].casefold() for e in cal.get('rows',[])}: reasons.append('India/global economic calendar unavailable or stale.')
    for s,x in snaps.items():
        if x['status']=='disabled': continue
        if s in SOURCES:
            for a in x['rows']:
                d=stamp(a['published'])
                if d and timedelta(0)<=now-d<=timedelta(hours=6) and a['impact']=='high attention': reasons.append('Recent high-attention headline: '+a['title'])
        else:
            for e in x['rows']:
                if e['high_attention'] and e['date']==now.astimezone(IST).date().isoformat(): reasons.append('Scheduled high-attention release today: '+e['title'])
    return {'blocked':bool(reasons),'reasons':list(dict.fromkeys(reasons))[:20],'fresh_sources':fresh,'method':'Conservative headline and calendar heuristic. No guarantee of complete coverage or price direction.'}

class Intelligence:
    def __init__(self,vault): self.vault=vault; self.store=Store(vault.path); self.lock=asyncio.Lock(); self.sentiment=Sentiment()
    async def refresh(self):
        if self.lock.locked(): return {'status':'busy'}
        async with self.lock:
            now=utcnow(); jobs={}
            if os.getenv('ENABLE_NEWS_RSS','false').lower()=='true': jobs.update({s:news_source for s in RSS})
            for s,k in [('NewsAPI','NEWSAPI_KEY'),('GNews','GNEWS_API_KEY'),('Finnhub','FINNHUB_API_KEY')]:
                if self.vault.get(k): jobs[s]=news_source
            for s,k in [('FRED','FRED_API_KEY'),('Trading Economics','TRADING_ECONOMICS_KEY')]:
                if self.vault.get(k): jobs[s]=calendar_source
            previous=self.store.snapshot()
            for source in set(SOURCES)|{'FRED','Trading Economics'}:
                if source in previous and source not in jobs: self.store.disable(source,now)
            for source in ('FRED','Trading Economics'):
                prev=previous.get(source,{})
                last=stamp(prev.get('success'))
                if source in jobs and prev.get('status')=='ok' and last and timedelta(0)<=now-last<timedelta(hours=6): jobs.pop(source)
            async with httpx.AsyncClient(timeout=12,follow_redirects=False,trust_env=False,headers={'User-Agent':'MarketCompass/0.5 (personal research)'}) as c:
                async def one(s,fn):
                    try: return s,await asyncio.wait_for(fn(c,self.vault,s,now),timeout=25)
                    except Exception as e: log.warning('Intelligence source %s failed (%s)',s,type(e).__name__); return s,None
                results=await asyncio.gather(*(one(s,fn) for s,fn in jobs.items()))
            old=self.store.snapshot()
            for s,rows in results:
                if rows is not None and s in SOURCES and os.getenv('ENABLE_FINBERT','false').lower()=='true':
                    cached={a['id']:a['sentiment'] for a in old.get(s,{}).get('rows',[]) if a['sentiment']}; pending=[]
                    for a in rows:
                        if a['id'] in cached: a['sentiment']=cached[a['id']]
                        else: pending.append(a)
                    try:
                        scores=await asyncio.to_thread(self.sentiment,[a['title'] for a in pending])
                        for a,p in zip(pending,scores): a['sentiment']=p
                    except Exception as e: log.warning('FinBERT unavailable (%s)',type(e).__name__)
                self.store.save(s,now,rows)
                if rows is not None and s in SOURCES:
                    for a in rows:
                        if a['impact']=='high attention' and timedelta(0)<=now-stamp(a['published'])<=timedelta(hours=6): self.store.notice('headline:'+a['title_key'],'event',a['title']+' — '+a['publisher'],now)
            r=risk(self.store,now)
            if r['blocked']: self.store.notice('risk:'+now.astimezone(IST).date().isoformat(),'risk','News risk gate blocked. '+r['reasons'][0],now)
            lifecycle_notices(self.store,now)
            from .alerts import dispatch
            await dispatch(self.store,self.vault,now)
            return {'status':'completed' if jobs else 'no_sources_configured','sources':{s:'ok' if rows is not None else 'failed' for s,rows in results}}
    async def loop(self):
        while True:
            try: await self.refresh()
            except Exception as e: log.warning('Intelligence job failed (%s)',type(e).__name__)
            try: delay=max(300,min(3600,int(os.getenv('NEWS_REFRESH_SECONDS','900'))))
            except ValueError: delay=900
            await asyncio.sleep(delay)
