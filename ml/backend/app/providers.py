import asyncio, math, os, logging
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
import httpx
from .catalog import CAT,KITE,UPSTOX,TWELVE
log=logging.getLogger(__name__)
def number(x):
 try:
    n=float(x); return n if math.isfinite(n) else None
 except (ValueError,TypeError,OverflowError): return None
def stamp(x,local=False):
 try:
    if isinstance(x,(int,float)) or (isinstance(x,str) and x.isdigit()):
      n=float(x); return datetime.fromtimestamp(n/1000 if n>1e11 else n,timezone.utc).isoformat()
    d=datetime.fromisoformat(str(x).replace('Z','+00:00'))
    if d.tzinfo is None:
      if not local: return None
      d=d.replace(tzinfo=ZoneInfo('Asia/Kolkata'))
    return d.astimezone(timezone.utc).isoformat()
 except (ValueError,TypeError,OverflowError,OSError): return None
def quote(id,price,previous,source,quality,asof=None,volume=None,history=None):
 p=number(price); prev=number(previous)
 if p is None or p<=0: return None
 meta={k:v for k,v in CAT[id].items() if k!='example'}
 return dict(meta,price=p,change_pct=round((p/prev-1)*100,3) if prev and prev>0 else None,source=source,quality=quality,asof=asof,volume=number(volume),history=history or [])
def demo(id):
 i=list(CAT).index(id); p=CAT[id]['example']; delta=((i*37)%29-13)/10
 h=[round(p*(1+(((j*13+i*17)%23)-11)*.0015+(j-19)*delta/1900),4) for j in range(19)]+[p]
 return quote(id,p,p/(1+delta/100),'Synthetic example','demo',None,100000+i*123431 if CAT[id]['group']=='Stocks' else None,h)
async def get(client,url,**kw):
 r=await client.get(url,**kw); r.raise_for_status(); d=r.json()
 if not isinstance(d,dict) or d.get('status') in ('error','failed') or d.get('error'): raise ValueError('provider rejected request')
 return d
async def broker(client,vault,which):
 if which=='zerodha':
    key,token=vault.get('KITE_API_KEY'),vault.get('KITE_ACCESS_TOKEN'); mapping=KITE
    if not key or not token: return {}
    data=(await get(client,'https://api.kite.trade/quote',params=[('i',x) for x in mapping.values()],headers={'Authorization':f'token {key}:{token}','X-Kite-Version':'3'}))['data']
 else:
    token=vault.get('UPSTOX_ACCESS_TOKEN'); mapping=UPSTOX
    if not token: return {}
    data=(await get(client,'https://api.upstox.com/v2/market-quote/quotes',params={'instrument_key':','.join(mapping.values())},headers={'Authorization':f'Bearer {token}'}))['data']
 out={}
 for id,sym in mapping.items():
    row=data.get(sym if which=='zerodha' else sym.replace('|',':')) or {}
    q=quote(id,row.get('last_price'),row.get('ohlc',{}).get('close'),which,'provider',stamp(row.get('last_trade_time') or row.get('timestamp'),local=True),row.get('volume'))
    if q: out[id]=q
 return out
async def twelve(client,vault):
 key=vault.get('TWELVE_DATA_API_KEY')
 if not key: return {}
 data=await get(client,'https://api.twelvedata.com/quote',params={'symbol':','.join(TWELVE.values()),'apikey':key})
 out={}
 for id,sym in TWELVE.items():
    row=data.get(sym,{})
    q=quote(id,row.get('close'),row.get('previous_close'),'Twelve Data','provider',stamp(row.get('timestamp')),row.get('volume'))
    if q: out[id]=q
 return out

def yahoo_sync(ids):
 import yfinance as yf
 symbols=[CAT[i]['symbol'] for i in ids]
 frame=yf.download(symbols,period='1mo',interval='1d',group_by='ticker',auto_adjust=False,threads=False,progress=False,timeout=5)
 out={}
 for id in ids:
    try:
      f=frame[CAT[id]['symbol']] if getattr(frame.columns,'nlevels',1)>1 else frame
      s=f['Close'].dropna(); vals=[float(x) for x in s.tail(20) if number(x) is not None]
      if not vals: continue
      # Daily candle date is a session label, not an exact trade timestamp.
      q=quote(id,vals[-1],vals[-2] if len(vals)>1 else None,'Yahoo Finance (unofficial)','daily',None,None,vals)
      if q: q['session_date']=str(s.index[-1].date()); out[id]=q
    except (KeyError,IndexError,TypeError,ValueError): continue
 return out
async def test_provider(client,v,p):
 if p in ('zerodha','upstox'): return bool(await broker(client,v,p))
 if p=='twelve': return bool(await twelve(client,v))
 if p=='alpha':
    d=await get(client,'https://www.alphavantage.co/query',params={'function':'GLOBAL_QUOTE','symbol':'IBM','apikey':v.get('ALPHA_VANTAGE_API_KEY')}); return bool(d.get('Global Quote',{}).get('05. price'))
 if p=='finnhub':
    d=await get(client,'https://finnhub.io/api/v1/quote',params={'symbol':'AAPL','token':v.get('FINNHUB_API_KEY')}); return bool(number(d.get('c')))
 if p=='newsapi': return (await get(client,'https://newsapi.org/v2/top-headlines',params={'country':'us','pageSize':1},headers={'X-Api-Key':v.get('NEWSAPI_KEY')})).get('status')=='ok'
 if p=='gnews': return 'articles' in await get(client,'https://gnews.io/api/v4/top-headlines',params={'lang':'en','max':1,'apikey':v.get('GNEWS_API_KEY')})
 if p=='fred': return 'seriess' in await get(client,'https://api.stlouisfed.org/fred/series',params={'series_id':'DGS10','api_key':v.get('FRED_API_KEY'),'file_type':'json'})
 if p=='tradingeconomics':
    from .intelligence import calendar_source,utcnow
    return bool(await calendar_source(client,v,'Trading Economics',utcnow()))
 if p=='openai': return 'data' in await get(client,'https://api.openai.com/v1/models',headers={'Authorization':'Bearer '+v.get('OPENAI_API_KEY')})
 if p=='anthropic': return 'data' in await get(client,'https://api.anthropic.com/v1/models',headers={'x-api-key':v.get('ANTHROPIC_API_KEY'),'anthropic-version':'2023-06-01'})
 return False
