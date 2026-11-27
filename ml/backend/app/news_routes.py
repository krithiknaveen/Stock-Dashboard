import os,re
from fastapi import APIRouter,Request,HTTPException
from .advisor import local
from .intelligence import view
from .alerts import CHANNELS,send
router=APIRouter(prefix='/api/intelligence')
@router.get('')
def overview(request:Request):
    local(request); service=request.app.state.intelligence
    return {**view(service.store),'scheduler_enabled':os.getenv('ENABLE_NEWS_SCHEDULER','false').lower()=='true','external_alerts_enabled':os.getenv('ENABLE_EXTERNAL_ALERTS','false').lower()=='true'}
@router.post('/refresh')
async def refresh(request:Request):
    local(request); service=request.app.state.intelligence
    # Prevent repeated manual refreshes from burning provider quota.
    import time
    now=time.monotonic()
    if now-getattr(service,'last_manual',-1e9)<60: raise HTTPException(429,'Refresh limited to once per minute')
    service.last_manual=now
    return await service.refresh()
@router.get('/notifications')
def notifications(request:Request):
    local(request); s=request.app.state.intelligence.store
    return {'notices':s.notices(),'deliveries':s.deliveries()}
@router.post('/notifications/{key}/read')
def read(key:str,request:Request):
    local(request)
    if not re.fullmatch(r'[a-f0-9]{64}',key): raise HTTPException(422,'Invalid notice ID')
    request.app.state.intelligence.store.read(key); return {'ok':True}
@router.post('/test/{channel}')
async def test(channel:str,request:Request):
    local(request)
    if channel not in CHANNELS: raise HTTPException(404,'Unknown channel')
    try:
        await send(channel,request.app.state.vault,'',check=True)
        return {'status':'connected','message':'Credential/recipient endpoint accepted; no message sent.'}
    except Exception: return {'status':'failed','message':'Check credential, configuration, network and entitlement.'}
