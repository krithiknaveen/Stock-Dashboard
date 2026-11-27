import asyncio, logging, os
from datetime import datetime,timezone,timedelta
from typing import Literal
from fastapi import APIRouter,Request,HTTPException
from pydantic import BaseModel,Field
from .advisor import local
from .portfolio import quote_marks,parse_csv,ticker,money
from .calendar import session
from .lessons import LESSONS
router=APIRouter(prefix='/api/portfolio')
log=logging.getLogger(__name__)
class Trade(BaseModel):
    symbol:str=Field(max_length=30); side:Literal['BUY','SELL']; quantity:int=Field(gt=0,le=1000000,strict=True); price:float=Field(gt=0,le=1e9,allow_inf_nan=False); fee:float=Field(default=0,ge=0,le=1e9,allow_inf_nan=False); date:str=Field(max_length=10); note:str=Field(default='',max_length=500); request_id:str=Field(min_length=8,max_length=80); price_mode:Literal['manual','provider']='manual'
class Import(BaseModel):
    csv:str=Field(max_length=14000)
class Watch(BaseModel):
    symbol:str=Field(max_length=30); note:str=Field(default='',max_length=300)
class Alert(BaseModel):
    symbol:str=Field(max_length=30); direction:Literal['above','below']; threshold:float=Field(gt=0,le=1e9,allow_inf_nan=False)
class Mark(BaseModel):
    symbol:str=Field(max_length=30); price:float=Field(gt=0,le=1e9,allow_inf_nan=False)
class Note(BaseModel):
    trade_id:str=Field(max_length=32); note:str=Field(min_length=1,max_length=1000)
class Quiz(BaseModel):
    answer:int=Field(ge=0,le=3,strict=True)
def db(request):
    local(request); return request.app.state.portfolio
async def marks(request):
    return quote_marks(await request.app.state.market.snapshot(),datetime.now(timezone.utc))
def attempt(f,*a):
    try:return f(*a)
    except ValueError as e:raise HTTPException(422,str(e)) from None
@router.get('/ledger/{mode}')
async def summary(mode:Literal['real','paper'],request:Request):
    s=db(request); m=await marks(request) if mode=='real' else {}; return s.summary(mode,m)
@router.post('/ledger/{mode}')
async def add(mode:Literal['real','paper'],body:Trade,request:Request):
    s=db(request); r=body.model_dump()
    if body.price_mode=='provider':
        if mode!='paper': raise HTTPException(422,'Real records require actual executed price')
        now=datetime.now(timezone.utc)
        if session(now)['state']!='Scheduled open': raise HTTPException(422,'Quote-based simulation requires a verified scheduled open session')
        m=(await marks(request)).get(attempt(ticker,body.symbol))
        if not m or not m['alertable'] or now-datetime.fromisoformat(m['observed'])>timedelta(minutes=5): raise HTTPException(422,'Need a timestamped provider quote no older than five minutes; use manual simulation instead')
        r['price']=money(m['price']); r['_source']='Simulated provider reference: '+m['source']+' '+m['observed']
    return {'ids':attempt(s.add,[r],mode)}
@router.delete('/ledger/real/{id}')
def remove(id:str,request:Request):
    attempt(db(request).remove_last_real,id); return {'ok':True}
@router.post('/import')
def import_csv(body:Import,request:Request):
    s=db(request); return {'ids':attempt(s.add,attempt(parse_csv,body.csv),'real')}
@router.put('/paper-mark')
def mark(body:Mark,request:Request):
    attempt(db(request).paper_mark,body.symbol,body.price); return {'ok':True}
@router.get('/watch')
async def watchlist(request:Request):
    s=db(request); return {'watch':s.watchlist(await marks(request)),'alerts':s.alerts()}
@router.put('/watch')
def watch(body:Watch,request:Request):
    attempt(db(request).watch,body.symbol,body.note); return {'ok':True}
@router.delete('/watch/{symbol}')
def unwatch(symbol:str,request:Request):
    attempt(db(request).unwatch,symbol); return {'ok':True}
@router.post('/alerts')
def alert(body:Alert,request:Request):
    return {'id':attempt(db(request).alert,body.symbol,body.direction,body.threshold)}
@router.delete('/alerts/{id}')
def cancel(id:str,request:Request):
    db(request).cancel(id); return {'ok':True}
async def refresh(app):
    snapshot=await app.state.market.snapshot(); now=datetime.now(timezone.utc); m=quote_marks(snapshot,now); service=app.state.intelligence
    await asyncio.to_thread(app.state.portfolio.check_alerts,m,service.store,now)
    from .alerts import dispatch
    await dispatch(service.store,app.state.vault,now)
@router.post('/alerts/check')
async def check(request:Request):
    db(request); await refresh(request.app); return {'ok':True}
async def loop(app):
    while True:
        try: await refresh(app)
        except Exception as e: log.warning('Price alert refresh failed (%s)',type(e).__name__)
        await asyncio.sleep(max(60,int(os.getenv('PRICE_ALERT_SECONDS','120'))))
@router.get('/journal')
def notes(request:Request): return {'notes':db(request).notes()}
@router.post('/journal')
def journal(body:Note,request:Request):
    attempt(db(request).journal,body.trade_id,body.note); return {'ok':True}
@router.get('/learn')
def learn(request:Request):
    return {'lessons':[{k:v for k,v in x.items() if k not in ('answer','explanation')} for x in LESSONS],'completed':db(request).progress()}
@router.post('/learn/{id}')
def quiz(id:str,body:Quiz,request:Request):
    s=db(request); lesson=next((x for x in LESSONS if x['id']==id),None)
    if not lesson or body.answer>=len(lesson['options']): raise HTTPException(422,'Unknown lesson or answer')
    correct=body.answer==lesson['answer']
    if correct:s.complete(id)
    return {'correct':correct,'explanation':lesson['explanation'] if correct else 'Not quite. Review the lesson and try again.'}
