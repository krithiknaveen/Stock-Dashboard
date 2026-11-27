"""Local single-owner accounting. Integer paise, FIFO lots, no broker orders."""
import csv, io, math, os, re, sqlite3, uuid, hashlib
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from .calendar import IST
from . import durable
from .catalog import CAT

INITIAL=100_000_000 # paise
MAX_ROWS=500
STOCKS={v['symbol']:v for v in CAT.values() if v['group']=='Stocks'}

def ticker(x):
    x=str(x).strip().upper()
    if x in CAT and CAT[x]['group']=='Stocks': x=CAT[x]['symbol']
    if not re.fullmatch(r'[A-Z0-9][A-Z0-9&_-]{0,24}\.(NS|BO)',x): raise ValueError('Use an exact NSE/BSE equity ticker, e.g. INFY.NS')
    return x

def paise(x,zero=False):
    try:
        d=Decimal(str(x))
        if not d.is_finite() or d>Decimal('1000000000') or d<0 or (not zero and d==0): raise ValueError()
        n=int((d*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
        if not zero and n==0: raise ValueError()
        return n
    except (InvalidOperation,TypeError,ValueError): raise ValueError('Invalid INR amount') from None

def qty(x):
    try:
        n=int(x)
        if isinstance(x,bool) or Decimal(str(x))!=n or not 1<=n<=1000000: raise ValueError()
        return n
    except (ValueError,TypeError,OverflowError,InvalidOperation): raise ValueError('Quantity must be a positive whole number') from None

def day(x,now):
    try: d=date.fromisoformat(str(x))
    except ValueError: raise ValueError('Use YYYY-MM-DD') from None
    if d>now.astimezone(IST).date() or d<date(1990,1,1): raise ValueError('Transaction date outside allowed range')
    return d.isoformat()

def money(p): return p/100

def fees(amount,buy):
    # Same illustrative NSE delivery schedule as Phase 3; amounts in paise.
    a=Decimal(amount); charge=a*(Decimal('.001')+Decimal('.0000307')*Decimal('1.18')+(Decimal('.00015') if buy else 0))+(0 if buy else 1534)
    return int(charge.quantize(Decimal('1'),rounding=ROUND_HALF_UP))

def xirr(flows):
    """Return annualized IRR only for conventional, uniquely signed cash flows.
    Conservative: multiple sign changes, short periods, or no root => unavailable."""
    by={}
    for d,v in flows: by[d]=by.get(d,0)+v
    a=sorted((date.fromisoformat(d),v) for d,v in by.items() if v)
    if len(a)<2 or a[0][1]>=0 or a[-1][1]<=0 or (a[-1][0]-a[0][0]).days<30: return None
    if sum((a[i][1]>0)!=(a[i-1][1]>0) for i in range(1,len(a)))!=1: return None
    def f(lograte): return sum(v*math.exp(-lograte*(d-a[0][0]).days/365) for d,v in a)
    lo,hi=-15.,15.
    if f(lo)*f(hi)>=0: return None
    for _ in range(100):
        m=(lo+hi)/2
        if f(m)>0: lo=m
        else: hi=m
    return math.expm1((lo+hi)/2)

def quote_marks(snapshot,now):
    """Only provider observations with explicit time/session provenance; stale marks omitted."""
    out={}
    for q in snapshot.get('quotes',[]):
        if q.get('group')!='Stocks' or q.get('unit')!='INR' or q.get('quality') not in ('daily','provider'): continue
        try:
            p=paise(q['price']); symbol=ticker(q['symbol']); source=q['source']
            if not source: continue
            if q['quality']=='provider':
                t=datetime.fromisoformat(q['asof']); age=now-t
                if t.tzinfo is None or not timedelta(0)<=age<=timedelta(minutes=20): continue
                observed=t.astimezone(timezone.utc).isoformat(); alertable=True
            else:
                d=date.fromisoformat(q['session_date']); age=(now.astimezone(IST).date()-d).days
                if not 0<=age<=4: continue
                observed=d.isoformat(); alertable=False
            out[symbol]={'price':p,'source':source,'observed':observed,'quality':q['quality'],'alertable':alertable}
        except (ValueError,TypeError,KeyError,OverflowError): continue
    return out

def replay(rows,mode):
    lots={}; realized=0; cash=INITIAL; flows=[]; closed=[]; balances={}
    for r in rows:
        sym=r['symbol']; n=r['quantity']; amount=n*r['price']; f=r['fee']; ls=lots.setdefault(sym,[])
        if r['side']=='BUY':
            if mode=='paper' and amount+f>cash: raise ValueError('Insufficient virtual cash')
            ls.append([n,amount+f,r['date']]); cash-=amount+f; flows.append((r['date'],-amount-f))
        else:
            if sum(l[0] for l in ls)<n: raise ValueError('Sale exceeds available quantity; shorting disabled')
            remaining=n; basis=0
            while remaining:
                lot=ls[0]; take=min(remaining,lot[0]); part=lot[1] if take==lot[0] else lot[1]*take//lot[0]
                lot[0]-=take; lot[1]-=part; basis+=part; remaining-=take
                if not lot[0]: ls.pop(0)
            if amount<f: raise ValueError('Sale proceeds below fees')
            pnl=amount-f-basis; realized+=pnl; cash+=amount-f; flows.append((r['date'],amount-f)); closed.append({'id':r['id'],'symbol':sym,'date':r['date'],'pnl':money(pnl)})
        balances[r['id']]=cash
    return lots,realized,cash,flows,closed,balances

class Portfolio:
    def __init__(self,root):
        self.db=Path(root)/'portfolio.sqlite3'; self.db.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as c:
            c.executescript('''CREATE TABLE IF NOT EXISTS trades(seq INTEGER PRIMARY KEY AUTOINCREMENT,id TEXT UNIQUE,mode TEXT, symbol TEXT,side TEXT,quantity INTEGER,price INTEGER,fee INTEGER,date TEXT,note TEXT,source TEXT,created TEXT,request_id TEXT UNIQUE);
            CREATE TABLE IF NOT EXISTS watch(symbol TEXT PRIMARY KEY, note TEXT);
            CREATE TABLE IF NOT EXISTS price_alert(id TEXT PRIMARY KEY,symbol TEXT,direction TEXT,threshold INTEGER,state TEXT,prev INTEGER,observed TEXT,source TEXT,fired TEXT,message TEXT);
            CREATE TABLE IF NOT EXISTS paper_marks(symbol TEXT PRIMARY KEY, price INTEGER, observed TEXT);
            CREATE TABLE IF NOT EXISTS progress(lesson TEXT PRIMARY KEY,completed TEXT);
            CREATE TABLE IF NOT EXISTS journal(id TEXT PRIMARY KEY,trade_id TEXT, note TEXT,created TEXT);''')
        durable.protect(self.db)
    @contextmanager
    def connect(self):
        with durable.connect(self.db,row_factory=sqlite3.Row) as c: yield c
    def rows(self,c,mode): return [dict(r) for r in c.execute('SELECT * FROM trades WHERE mode=? ORDER BY date,seq',(mode,))]
    def normalize(self,r,mode,now):
        side=str(r.get('side','')).upper(); sym=ticker(r.get('symbol','')); n=qty(r.get('quantity')); p=paise(r.get('price')); f=paise(r.get('fee',0),True)
        if side not in ('BUY','SELL'): raise ValueError('Side must be BUY or SELL')
        d=day(r.get('date'),now); note=str(r.get('note',''))[:500]
        if n*p>10**13: raise ValueError('Trade notional too large')
        if len(str(r.get('request_id','')))>80: raise ValueError('Request ID too long')
        if mode=='paper':
            d=now.astimezone(IST).date().isoformat(); p=int((Decimal(p)*(Decimal('1.0005') if side=='BUY' else Decimal('.9995'))).quantize(Decimal('1'),rounding=ROUND_HALF_UP)); f=fees(n*p,side=='BUY')
            if p<=0: raise ValueError('Paper fill rounds below one paise')
        return {'id':uuid.uuid4().hex,'mode':mode,'symbol':sym,'side':side,'quantity':n,'price':p,'fee':f,'date':d,'note':note,'source':r.get('_source','manual fictional paper fill') if mode=='paper' else 'user-entered actual transaction (unverified)','created':now.isoformat(),'request_id':str(r.get('request_id') or uuid.uuid4().hex)}
    def add(self,items,mode,now=None):
        now=now or datetime.now(timezone.utc)
        if mode not in ('real','paper') or not 1<=len(items)<=MAX_ROWS: raise ValueError('Invalid ledger or row count')
        data=[self.normalize(r,mode,now) for r in items]
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE'); old=self.rows(c,mode)
            if len(old)+len(data)>10000: raise ValueError('Local ledger limit reached')
            ids=[]
            for r in data:
                previous=c.execute('SELECT * FROM trades WHERE request_id=?',(r['request_id'],)).fetchone()
                if previous:
                    if any(previous[k]!=r[k] for k in ('mode','symbol','side','quantity','price','fee','date','note','source')): raise ValueError('Request ID already used for different transaction')
                    ids.append(previous['id']); continue
                c.execute('INSERT INTO trades(id,mode,symbol,side,quantity,price,fee,date,note,source,created,request_id) VALUES(:id,:mode,:symbol,:side,:quantity,:price,:fee,:date,:note,:source,:created,:request_id)',r); ids.append(r['id'])
            replay(self.rows(c,mode),mode) # rollback entire batch if invalid
        return ids
    def remove_last_real(self,id):
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE'); rows=self.rows(c,'real')
            if not rows or rows[-1]['id']!=id: raise ValueError('Only the last chronological real transaction may be removed')
            c.execute('DELETE FROM trades WHERE id=? AND mode=\'real\'',(id,))
    def summary(self,mode,marks,now=None):
        now=now or datetime.now(timezone.utc)
        with self.connect() as c: rows=self.rows(c,mode)
        lots,realized,cash,flows,closed,balances=replay(rows,mode); holdings=[]; total=0; cost=0; missing=[]; sectors={}; warnings=[]
        # Keep real valuations and manually entered hypothetical paper marks separate.
        if mode=='paper':
            with self.connect() as c: marks={r['symbol']:{'price':r['price'],'observed':r['observed'],'source':'User-entered hypothetical mark','quality':'fictional','alertable':False} for r in c.execute('SELECT * FROM paper_marks')}
            marks={k:v for k,v in marks.items() if timedelta(0)<=now-datetime.fromisoformat(v['observed'])<=timedelta(days=1)}
        for sym,ls in lots.items():
            if not ls: continue
            n=sum(l[0] for l in ls); b=sum(l[1] for l in ls); cost+=b; mark=marks.get(sym); sector=STOCKS.get(sym,{}).get('sector','Unknown'); value=n*mark['price'] if mark else None
            if value is not None and mode=='real' and (datetime.fromisoformat(mark['observed']).astimezone(IST).date().isoformat() if 'T' in mark['observed'] else mark['observed'])<max(l[2] for l in ls): mark=None; value=None
            if value is None: missing.append(sym)
            else: total+=value; sectors[sector]=sectors.get(sector,0)+value
            holdings.append({'symbol':sym,'sector':sector,'quantity':n,'cost':money(b),'avg_cost':money(b)/n,'value':money(value) if value is not None else None,'unrealized':money(value-b) if value is not None else None,'mark':{**mark,'price':money(mark['price'])} if mark else None})
        complete=not missing; weights={k:v/total for k,v in sectors.items()} if complete and total else {}; stock_weights=[h['value']/(total/100) for h in holdings] if complete and total else []
        if missing: warnings.append('Missing eligible marks: totals, unrealized P&L and XIRR withheld.')
        if cost and any(h['cost']/(cost/100)>.20 for h in holdings): warnings.append('At least one holding exceeds 20% of remaining cost basis (not current market exposure).')
        if any(w>.20 for w in stock_weights): warnings.append('Single stock exceeds 20% of marked equity holdings (illustrative concentration threshold).')
        if any(w>.40 for w in weights.values()): warnings.append('Sector exceeds 40% of marked equity holdings (illustrative concentration threshold).')
        if 'Unknown' in weights: warnings.append('Sector allocation is incomplete; unknown companies grouped together.')
        if mode=='paper' and holdings: warnings.append('Paper fills and hypothetical marks; all cash, equity and P&L are simulated. Marks expire after 24 hours.')
        if mode=='paper' and complete and cash+total<INITIAL*.98: warnings.append('Virtual equity is more than 2% below starting capital; review risk (not a daily-loss measure).')
        today=now.astimezone(IST).date().isoformat(); daily_realized=sum(r['pnl'] for r in closed if r['date']==today)
        if mode=='paper' and daily_realized<=-money(INITIAL)*.02: warnings.append('Virtual realized losses today exceed 2% of starting capital; this excludes open-position movements.')
        if complete and len({(h['mark']['source'],h['mark']['observed']) for h in holdings})>1: warnings.append('Valuation uses non-synchronous observations; check each source and timestamp.')
        rate=xirr(flows+[(today,total)]) if mode=='real' and complete and rows and all((datetime.fromisoformat(h['mark']['observed']).astimezone(IST).date().isoformat() if 'T' in h['mark']['observed'] else h['mark']['observed'])==today for h in holdings) else None
        pnl_by_id={v['id']:v['pnl'] for v in closed}
        # No implied annualization if valuations are dated before today.
        return {'mode':mode,'holdings':holdings,'cost_basis':money(cost),'value':money(total) if complete else None,'unrealized':money(total-cost) if complete else None,'realized':money(realized),'cash':money(cash) if mode=='paper' else None,'equity':money(cash+total) if mode=='paper' and complete else None,'initial_cash':money(INITIAL) if mode=='paper' else None,'xirr':rate,'sector_weights':weights,'effective_stocks':1/sum(w*w for w in stock_weights) if stock_weights else None,'largest_stock_weight':max(stock_weights) if stock_weights else None,'stress_loss_10pct':money(total)*.10 if complete else None,'daily_realized':daily_realized,'closed_sales':len(closed),'profitable_sales':sum(r['pnl']>0 for r in closed),'warnings':warnings,'missing':missing,'closed':closed,'transactions':[{**r,'price':money(r['price']),'fee':money(r['fee']),'cash_after':money(balances[r['id']]) if mode=='paper' else None,'realized_pnl':pnl_by_id.get(r['id'])} for r in rows[-500:]],'transaction_count':len(rows),'tax_note':'Before income tax; fees included. No dividends, splits or other corporate actions accounted automatically.'}
    def paper_mark(self,symbol,price,now=None):
        with self.connect() as c: c.execute('INSERT OR REPLACE INTO paper_marks VALUES (?,?,?)',(ticker(symbol),paise(price),(now or datetime.now(timezone.utc)).isoformat()))
    def watch(self,symbol,note):
        sym=ticker(symbol)
        with self.connect() as c: c.execute('INSERT OR REPLACE INTO watch VALUES (?,?)',(sym,str(note)[:300]))
    def unwatch(self,symbol):
        with self.connect() as c: c.execute('DELETE FROM watch WHERE symbol=?',(ticker(symbol),))
    def watchlist(self,marks):
        with self.connect() as c: rows=[dict(r) for r in c.execute('SELECT * FROM watch ORDER BY symbol')]
        for r in rows:
            m=marks.get(r['symbol']); r['mark']={**m,'price':money(m['price'])} if m else None
        return rows
    def alert(self,symbol,direction,threshold):
        if direction not in ('above','below'): raise ValueError('Invalid alert direction')
        sym=ticker(symbol)
        if sym not in STOCKS: raise ValueError('Price alerts require a tracked quote symbol')
        id=uuid.uuid4().hex
        with self.connect() as c: c.execute("INSERT INTO price_alert(id,symbol,direction,threshold,state) VALUES(?,?,?,?,'waiting')",(id,sym,direction,paise(threshold)))
        return id
    def alerts(self):
        with self.connect() as c: return [{**dict(r),'threshold':money(r['threshold']),'prev':money(r['prev']) if r['prev'] is not None else None} for r in c.execute('SELECT * FROM price_alert ORDER BY rowid DESC')]
    def cancel(self,id):
        with self.connect() as c: c.execute("UPDATE price_alert SET state='cancelled' WHERE id=? AND state='waiting'",(id,))
    def check_alerts(self,marks,store,now):
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            for r in c.execute("SELECT * FROM price_alert WHERE state='waiting'").fetchall():
                m=marks.get(r['symbol'])
                if not m or not m['alertable'] or (r['observed'] and m['observed']<=r['observed']): continue
                p=m['price']; old=r['prev'] if r['source']==m['source'] else None; t=r['threshold']; crossed=old is not None and ((old<t<=p) if r['direction']=='above' else (old>t>=p))
                c.execute('UPDATE price_alert SET prev=?,observed=?,source=? WHERE id=?',(p,m['observed'],m['source'],r['id']))
                if crossed:
                    msg=f"{r['symbol']} crossed {r['direction']} INR {money(t):.2f}; observed INR {money(p):.2f} ({m['source']}, {m['observed']}). Delayed/provider quote, not an execution price."
                    c.execute("UPDATE price_alert SET state='fired',fired=?,message=? WHERE id=?",(now.isoformat(),msg,r['id']))
            fired=c.execute("SELECT * FROM price_alert WHERE state='fired'").fetchall()
        for r in fired: store.notice('price:'+r['id'],'price alert',r['message'],datetime.fromisoformat(r['fired']))
    def journal(self,trade_id,note,now=None):
        if not str(note).strip(): raise ValueError('Journal note required')
        with self.connect() as c:
            if not c.execute("SELECT 1 FROM trades WHERE id=? AND mode='paper'",(trade_id,)).fetchone(): raise ValueError('Paper trade not found')
            c.execute('INSERT INTO journal VALUES (?,?,?,?)',(uuid.uuid4().hex,trade_id,str(note)[:1000],(now or datetime.now(timezone.utc)).isoformat()))
    def notes(self):
        with self.connect() as c: return [dict(r) for r in c.execute('SELECT * FROM journal ORDER BY created DESC LIMIT 500')]
    def complete(self,lesson):
        with self.connect() as c: c.execute('INSERT OR IGNORE INTO progress VALUES (?,?)',(lesson,datetime.now(timezone.utc).isoformat()))
    def progress(self):
        with self.connect() as c: return [r[0] for r in c.execute('SELECT lesson FROM progress')]

def parse_csv(raw):
    reader=csv.DictReader(io.StringIO(raw)); required={'date','symbol','side','quantity','price','fee'}
    if not reader.fieldnames or len(set(reader.fieldnames))!=len(reader.fieldnames) or not required<=set(reader.fieldnames) or not set(reader.fieldnames)<=required|{'note','request_id'}: raise ValueError('CSV columns: date,symbol,side,quantity,price,fee[,note,request_id]')
    rows=[]
    for r in reader:
        if None in r or any(r[k] is None or r[k]=='' for k in required): raise ValueError('Incomplete CSV row')
        r['request_id']=r.get('request_id') or 'csv-'+hashlib.sha256((raw+'\n'+str(len(rows))).encode()).hexdigest()
        rows.append(r)
        if len(rows)>MAX_ROWS: raise ValueError('Too many rows')
    return rows
