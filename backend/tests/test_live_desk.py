from datetime import datetime,timedelta
from types import SimpleNamespace
import asyncio
import httpx
import pytest
from fastapi import HTTPException
from backend.app import live_desk as d
from backend.app.calendar import IST

NOW=datetime(2026,12,4,9,55,15,tzinfo=IST)
KEY='NSE_EQ|INE002A01018'
def fixture(bear=False):
    start=NOW.replace(hour=9,minute=15,second=0)
    out=[]
    for i in range(8):
        c=100+i if not bear else 110-i
        o=c-.25 if not bear else c+.25
        v=100 if i<7 else 220
        out.append([(start+timedelta(minutes=5*i)).isoformat(),o,max(o,c)+.25,min(o,c)-.25,c,v,0])
    return out

def quote(price=107.1,seconds=2):
    ts=(NOW-timedelta(seconds=seconds)).isoformat()
    return {'instrument_token':KEY,'symbol':'RELIANCE','last_price':price,'last_trade_time':ts,'timestamp':ts,'depth':{'buy':[{'price':price-.05,'quantity':100}],'sell':[{'price':price+.05,'quantity':100}]},'volume':20000,'upper_circuit_limit':140,'lower_circuit_limit':70}

def norm(raw=None):return d.normalized_quote(raw or quote(),KEY,'RELIANCE',NOW)
def bars(bear=False):return d.complete_bars(fixture(bear),NOW)

def test_completed_breakout_entry_stop_target_and_expiry():
    r=d.evaluate(bars(),norm(),NOW,True)
    assert r['signal']=='BUY SETUP'; p=r['plan']; assert p['stop']<p['entry_low']<=p['entry_high']<p['target']; assert p['reward_risk_at_high']>=2;assert d.dt(p['expires_at'])==NOW.replace(minute=0,hour=10,second=0)

def test_bearish_exit_not_short():
    r=d.evaluate(bars(True),norm(quote(102.9)),NOW,True);assert r['signal']=='EXIT WATCH' and r['plan'] is None

def test_stale_future_and_closed_fail_closed():
    for seconds in (31,-1):assert d.evaluate(bars(),norm(quote(seconds=seconds)),NOW,True)['signal']=='WAIT'
    assert d.evaluate(bars(),norm(),NOW,False)['plan'] is None
    assert d.evaluate(bars(),norm(),NOW.replace(hour=15),True)['plan'] is None

def test_missing_depth_circuit_and_no_chase():
    raw=quote();raw['depth']={};assert d.evaluate(bars(),norm(raw),NOW,True)['plan'] is None
    raw=quote();raw['upper_circuit_limit']=108;assert d.evaluate(bars(),norm(raw),NOW,True)['plan'] is None
    assert d.evaluate(bars(),norm(quote(109)),NOW,True)['signal']=='NO CHASE'

def test_incomplete_and_duplicate_bars_and_open_bar_exclusion():
    f=fixture(); unfinished=[NOW.replace(second=0).isoformat(),100,101,99,100,100,0];assert len(d.complete_bars(f+[unfinished],NOW))==8
    for invalid in (f[:-1],f+[f[-1]],f[:3]+f[4:]):
        with pytest.raises(ValueError):d.complete_bars(invalid,NOW)

def test_quote_identity_and_missing_timestamp():
    raw=quote();raw['symbol']='INFY'
    with pytest.raises(ValueError):norm(raw)
    raw=quote();del raw['timestamp']
    with pytest.raises(ValueError):norm(raw)

@pytest.mark.asyncio
async def test_private_route_no_token():
    with pytest.raises(HTTPException) as e:await d.scan(SimpleNamespace(state=SimpleNamespace(account=None)))
    assert e.value.status_code==403
    request=SimpleNamespace(state=SimpleNamespace(account=('id','email')),app=SimpleNamespace(state=SimpleNamespace(vault=SimpleNamespace(get=lambda k:''))))
    with pytest.raises(HTTPException) as e:await d.scan(request)
    assert e.value.status_code==409

@pytest.mark.asyncio
async def test_mocked_provider_integration(monkeypatch):
    class Fixed(datetime):
        @classmethod
        def now(cls,tz=None):return NOW.astimezone(tz) if tz else NOW.replace(tzinfo=None)
    monkeypatch.setattr(d,'datetime',Fixed);monkeypatch.setattr(d,'UNIVERSE',('RELIANCE',))
    real=httpx.AsyncClient; calls=[]
    def handler(req):
        assert req.headers['authorization']=='Bearer fixture-token';calls.append(req.url.path)
        path=req.url.path
        if path.endswith('/instruments/search'): data=[{'instrument_key':KEY,'segment':'NSE_EQ','instrument_type':'EQ','trading_symbol':'RELIANCE'}]
        elif path.endswith('/quotes'):data={'NSE_EQ:RELIANCE':quote()}
        elif path.endswith('/status/NSE'):data={'exchange':'NSE','status':'NORMAL_OPEN','last_updated':NOW.replace(hour=9,minute=15,second=0).isoformat()}
        elif '/historical-candle/' in path:data={'candles':fixture()}
        else:raise AssertionError(path)
        return httpx.Response(200,json={'status':'success','data':data})
    monkeypatch.setattr(d.httpx,'AsyncClient',lambda **kw:real(**kw,transport=httpx.MockTransport(handler)))
    desk=d.Desk();r=await desk.snapshot('fixture-token');assert r['rows'][0]['signal']=='BUY SETUP';assert len(calls)==4
    await desk.snapshot('fixture-token');assert len(calls)==4
    assert 'fixture-token' not in str(r)
