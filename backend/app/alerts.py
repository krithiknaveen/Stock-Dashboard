"""Explicit opt-in outbound notifications; no implicit retry on ambiguous delivery."""
import asyncio, os, re, smtplib, ssl, logging
from datetime import timedelta
from email.message import EmailMessage
import httpx
log=logging.getLogger(__name__)
CHANNELS={'telegram':['TELEGRAM_BOT_TOKEN','TELEGRAM_CHAT_ID'],'email':['SMTP_HOST','SMTP_PORT','SMTP_USER','SMTP_PASSWORD','SMTP_FROM','SMTP_TO'],'whatsapp':['WHATSAPP_TOKEN','WHATSAPP_PHONE_ID','WHATSAPP_TO','WHATSAPP_TEMPLATE','WHATSAPP_LANGUAGE','WHATSAPP_GRAPH_VERSION']}
def config(v,ch): return {k:v.get(k) for k in CHANNELS[ch]}
def mail(c,message,check=False):
    port=int(c['SMTP_PORT']); ctx=ssl.create_default_context()
    if port not in (465,587): raise ValueError('Use SMTP TLS port 465 or 587')
    with (smtplib.SMTP_SSL(c['SMTP_HOST'],port,timeout=10,context=ctx) if port==465 else smtplib.SMTP(c['SMTP_HOST'],port,timeout=10)) as s:
        if port==587: s.starttls(context=ctx)
        s.login(c['SMTP_USER'],c['SMTP_PASSWORD'])
        if not check:
            m=EmailMessage(); m['Subject']='Market Compass research alert'; m['From']=c['SMTP_FROM']; m['To']=c['SMTP_TO']; m.set_content(message); s.send_message(m)
async def send(ch,v,message,check=False):
    c=config(v,ch)
    if not all(c.values()): raise ValueError('Missing configuration')
    if ch=='email':
        if os.getenv('PUBLIC_DEPLOYMENT','false').lower()=='true' or os.getenv('ENABLE_ACCOUNTS','false').lower()=='true': raise ValueError('SMTP custom-host connections restricted to private deployments')
        await asyncio.to_thread(mail,c,message,check); return
    async with httpx.AsyncClient(timeout=12,follow_redirects=False,trust_env=False) as client:
        if ch=='telegram':
            token=c['TELEGRAM_BOT_TOKEN']; chat=c['TELEGRAM_CHAT_ID']
            if not re.fullmatch(r'\d+:[A-Za-z0-9_-]+',token) or not re.fullmatch(r'-?\d+',chat): raise ValueError('Invalid Telegram configuration')
            r=await client.post('https://api.telegram.org/bot'+token+('/getChat' if check else '/sendMessage'),json={'chat_id':chat,**({} if check else {'text':message[:3500]})}); r.raise_for_status()
            if not r.json().get('ok'): raise ValueError('Telegram rejected request')
        else:
            ver=c['WHATSAPP_GRAPH_VERSION']; phone=c['WHATSAPP_PHONE_ID']; to=c['WHATSAPP_TO']
            if not re.fullmatch(r'v\d+\.\d+',ver) or not phone.isdigit() or not re.fullmatch(r'\d{8,15}',to): raise ValueError('Invalid WhatsApp configuration')
            url=f'https://graph.facebook.com/{ver}/{phone}'; h={'Authorization':'Bearer '+c['WHATSAPP_TOKEN']}
            if check:
                r=await client.get(url,headers=h,params={'fields':'id'}); r.raise_for_status()
                if r.json().get('id')!=phone: raise ValueError('Phone ID not verified')
            else:
                # Preapproved template with exactly one text body parameter; explicit recipient consent required.
                r=await client.post(url+'/messages',headers=h,json={'messaging_product':'whatsapp','to':to,'type':'template','template':{'name':c['WHATSAPP_TEMPLATE'],'language':{'code':c['WHATSAPP_LANGUAGE']},'components':[{'type':'body','parameters':[{'type':'text','text':message[:500].replace('\n',' ')}]}]}}); r.raise_for_status()
                if not r.json().get('messages'): raise ValueError('No provider message ID')
async def dispatch(store,v,now):
    from .intelligence import stamp
    if os.getenv('ENABLE_EXTERNAL_ALERTS','false').lower()!='true': return
    if hasattr(v,'external_opt_in') and not v.external_opt_in(): return
    for notice in store.notices()[:20]:
        age=now-stamp(notice['created'])
        if not timedelta(0)<=age<=timedelta(minutes=30): continue
        for ch in CHANNELS:
            if os.getenv('ENABLE_'+ch.upper()+'_ALERTS','false').lower()!='true' or not all(config(v,ch).values()): continue
            if not store.claim(notice['id'],ch): continue
            try:
                await send(ch,v,'Market Compass — '+notice['message']+' Educational research; not a trade instruction.')
                store.delivered(notice['id'],ch,'accepted')
            except Exception as e:
                log.warning('Alert channel %s failed (%s)',ch,type(e).__name__); store.delivered(notice['id'],ch,'failed_or_unknown')
