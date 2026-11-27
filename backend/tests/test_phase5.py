import asyncio,json
from datetime import datetime,timedelta,timezone
import httpx,pytest
from fastapi.testclient import TestClient
from backend.app.intelligence import Store,article,rss_rows,tags,view,risk,sentiment_row,calendar_row,news_source,Intelligence
from backend.app.settings import Vault
from backend.app import alerts
from backend.app.main import app
NOW=datetime(2026,11,27,10,tzinfo=timezone.utc)
def make(source='ET markets',title='Example fixture headline',url='https://example.invalid/a',now=NOW):
    return article(title,url,now.isoformat(),'Fixture',source,now)
def test_normalization_and_tags():
    a=make(title='Infosys and crude oil prices',url='https://example.invalid/a?utm_source=x&id=2#fragment')
    assert a['url']=='https://example.invalid/a?id=2' and a['stocks']==['INFY.NS'] and 'Auto' in a['sectors'] and a['sentiment'] is None
    assert not tags('profit and wariness')['topics']
    assert article('x','javascript:alert(1)',NOW.isoformat(),'x','ET markets',NOW) is None
    assert article('x','https://example.invalid','2026-11-27','x','ET markets',NOW) is None
    assert article('x','https://example.invalid',(NOW+timedelta(days=1)).isoformat(),'x','ET markets',NOW) is None

def test_rss_and_xml_safety():
    raw=b'<rss><channel><item><title>Fixture title</title><link>https://example.invalid/1</link><pubDate>Fri, 27 Nov 2026 09:00:00 GMT</pubDate></item></channel></rss>'
    assert len(rss_rows(raw,'ET markets',NOW))==1
    with pytest.raises(Exception): rss_rows(b'<!DOCTYPE x [<!ENTITY a "hello">]><rss>&a;</rss>','ET markets',NOW)

def test_store_dedup_and_failure(tmp_path):
    s=Store(tmp_path); s.save('ET markets',NOW,[make()]); s.save('Finnhub',NOW,[make('Finnhub',url='https://example.invalid/b')]); assert len(view(s,NOW)['articles'])==1
    s.save('ET markets',NOW+timedelta(minutes=1)); assert s.snapshot()['ET markets']['status']=='failed' and len(s.snapshot()['ET markets']['rows'])==1

def test_risk_fail_closed_and_high_attention(tmp_path):
    s=Store(tmp_path); assert risk(s,NOW)['blocked']; s.save('ET markets',NOW,[make()]); s.save('Finnhub',NOW,[make('Finnhub')]); s.save('Trading Economics',NOW,[calendar_row({'Event':'Fixture release','Country':c,'Date':'2026-11-28'},'Trading Economics') for c in ['India','United States']]); assert not risk(s,NOW)['blocked']; assert risk(s,NOW+timedelta(hours=1))['blocked']; s.save('ET markets',NOW,[make(title='Fixture: crude oil and sanctions')]); assert risk(s,NOW)['blocked']; s.disable('ET markets',NOW); assert risk(s,NOW)['blocked']

def test_sentiment_output_not_accuracy():
    x=sentiment_row([{'label':'positive','score':.7},{'label':'negative','score':.1},{'label':'neutral','score':.2}]); assert x['label']=='positive' and x['evaluated_accuracy'] is None and x['score']==pytest.approx(.6)
    with pytest.raises(ValueError): sentiment_row([{'label':'positive','score':1}])

def test_calendar_unknown_timezone():
    x=calendar_row({'Event':'GDP','Country':'India','Date':'2026-11-27T13:00:00','Importance':3},'Trading Economics'); assert x['time'] is None and x['high_attention']; assert calendar_row({'Event':'x','Date':'bad'},'FRED') is None

def test_newsapi_mock(tmp_path):
    v=Vault(tmp_path);v.save({'NEWSAPI_KEY':'fixture-key'})
    def response(r):
        assert r.headers['x-api-key']=='fixture-key';return httpx.Response(200,json={'status':'ok','articles':[{'title':'Fixture','url':'https://example.invalid/a','publishedAt':NOW.isoformat(),'source':{'name':'Fixture'}}]})
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(response)) as c:return await news_source(c,v,'NewsAPI',NOW)
    assert asyncio.run(run())[0]['publisher']=='Fixture'

def test_notification_dedup_and_dispatch(tmp_path,monkeypatch):
    s=Store(tmp_path); v=Vault(tmp_path); v.save({'TELEGRAM_BOT_TOKEN':'123:abc','TELEGRAM_CHAT_ID':'123'}); assert s.notice('fixture','event','Fixture message',NOW); assert not s.notice('fixture','event','Duplicate',NOW); sent=[]
    async def fake(*args,**kwargs): sent.append(args)
    monkeypatch.setattr(alerts,'send',fake);monkeypatch.setenv('ENABLE_EXTERNAL_ALERTS','false');monkeypatch.setenv('ENABLE_TELEGRAM_ALERTS','true'); asyncio.run(alerts.dispatch(s,v,NOW));assert not sent
    monkeypatch.setenv('ENABLE_EXTERNAL_ALERTS','true');asyncio.run(alerts.dispatch(s,v,NOW));asyncio.run(alerts.dispatch(s,v,NOW));assert len(sent)==1 and s.deliveries()[0]['state']=='accepted';s.read(s.notices()[0]['id']);assert s.notices()[0]['read']==1

def test_offline_api_and_auth(tmp_path,monkeypatch):
    monkeypatch.setenv('DATA_DIR',str(tmp_path));monkeypatch.setenv('ENABLE_NEWS_SCHEDULER','false');monkeypatch.setenv('ENABLE_NEWS_RSS','false');monkeypatch.setenv('ADMIN_TOKEN','fixture');monkeypatch.setenv('PUBLIC_DEPLOYMENT','false')
    for k in ['NEWSAPI_KEY','GNEWS_API_KEY','FINNHUB_API_KEY','FRED_API_KEY','TRADING_ECONOMICS_KEY']:monkeypatch.delenv(k,raising=False)
    with TestClient(app) as c:
        assert c.get('/api/intelligence').status_code==401; h={'X-Admin-Token':'fixture'}; d=c.get('/api/intelligence',headers=h).json();assert d['articles']==[] and d['risk']['blocked']; assert c.post('/api/intelligence/refresh',headers=h).json()['status']=='no_sources_configured';assert c.post('/api/intelligence/refresh',headers=h).status_code==429;assert c.get('/api/intelligence/notifications',headers=h).json()['notices'];assert c.get('/api/health').json()['phase']>=5;assert 'World news' in c.get('/').text

def test_calendar_import_and_lifecycle(tmp_path):
    from backend.app.calendar_import import read_events
    from backend.app.intelligence import lifecycle_notices
    f=tmp_path/'calendar.csv';f.write_text('date,title,country,source_url,publisher,category,importance\n2026-11-27,Fixture earnings,India,https://example.invalid/calendar,Fixture,earnings,3\n'); rows=read_events(f);s=Store(tmp_path);s.save('Operator calendar',NOW,rows);(tmp_path/'plans').mkdir();(tmp_path/'plans'/'FIX.NS_2026-11-26.json').write_text(json.dumps({'symbol':'FIX.NS','decision':'2026-11-26','created':(NOW-timedelta(days=1)).isoformat(),'valid_until':(NOW-timedelta(hours=1)).isoformat()})); lifecycle_notices(s,NOW);lifecycle_notices(s,NOW);assert {x['kind'] for x in s.notices()}=={'calendar','paper plan'};assert len(s.notices())==2;assert risk(s,NOW)['blocked'];assert view(s,NOW)['events'][0]['source'].startswith('Operator import (unverified)')

def test_gnews_finnhub_mock(tmp_path):
    v=Vault(tmp_path);v.save({'GNEWS_API_KEY':'fixture','FINNHUB_API_KEY':'fixture'})
    def response(r):
        if r.url.host=='gnews.io':return httpx.Response(200,json={'articles':[{'title':'Fixture GNews','url':'https://example.invalid/a','publishedAt':NOW.isoformat(),'source':{'name':'Fixture'}}]})
        assert r.headers['x-finnhub-token']=='fixture';return httpx.Response(200,json=[{'headline':'Fixture Finnhub','url':'https://example.invalid/b','datetime':int(NOW.timestamp()),'source':'Fixture'}])
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(response)) as c:return [await news_source(c,v,s,NOW) for s in ('GNews','Finnhub')]
    assert all(len(x)==1 for x in asyncio.run(run()))

def test_alert_transport_payloads(tmp_path,monkeypatch):
    v=Vault(tmp_path);v.save({'TELEGRAM_BOT_TOKEN':'123:abc','TELEGRAM_CHAT_ID':'456','WHATSAPP_TOKEN':'fixture','WHATSAPP_PHONE_ID':'1234','WHATSAPP_TO':'919999999999','WHATSAPP_TEMPLATE':'fixture','WHATSAPP_LANGUAGE':'en_US','WHATSAPP_GRAPH_VERSION':'v99.0'}); requests=[]
    def respond(r):
        requests.append(r);return httpx.Response(200,json={'ok':True,'messages':[{'id':'fixture'}],'id':'1234'})
    real=httpx.AsyncClient
    monkeypatch.setattr(alerts.httpx,'AsyncClient',lambda **kw:real(transport=httpx.MockTransport(respond),**kw))
    async def run():
        await alerts.send('telegram',v,'Fixture text',check=True); await alerts.send('telegram',v,'Fixture text');await alerts.send('whatsapp',v,'Fixture text',check=True);await alerts.send('whatsapp',v,'Fixture text')
    asyncio.run(run());assert requests[0].url.path.endswith('/getChat') and requests[1].url.path.endswith('/sendMessage');assert requests[2].method=='GET';assert json.loads(requests[3].content)['template']['components'][0]['parameters'][0]['text']=='Fixture text'

def test_smtp_tls_and_no_message_on_check(tmp_path,monkeypatch):
    v=Vault(tmp_path);v.save({'SMTP_HOST':'mail.example.invalid','SMTP_PORT':'587','SMTP_USER':'fixture','SMTP_PASSWORD':'secret','SMTP_FROM':'from@example.invalid','SMTP_TO':'to@example.invalid'});calls=[]
    class SMTP:
        def __init__(self,*a,**kw): calls.append('connect')
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def starttls(self,**kw): calls.append('tls')
        def login(self,*a): calls.append('login')
        def send_message(self,m): calls.append(m.get_content().strip())
    monkeypatch.setattr(alerts.smtplib,'SMTP',SMTP);monkeypatch.setenv('PUBLIC_DEPLOYMENT','false');asyncio.run(alerts.send('email',v,'Fixture',check=True));assert calls==['connect','tls','login'];asyncio.run(alerts.send('email',v,'Fixture'));assert calls[-1]=='Fixture'

def test_scheduled_failure_preserves_no_fake_news(tmp_path,monkeypatch):
    import backend.app.intelligence as module
    v=Vault(tmp_path);v.save({'NEWSAPI_KEY':'fixture'});i=Intelligence(v);monkeypatch.setenv('ENABLE_NEWS_RSS','false');monkeypatch.setenv('ENABLE_EXTERNAL_ALERTS','false')
    async def fail(*a): raise httpx.ConnectError('fixture failure')
    monkeypatch.setattr(module,'news_source',fail);r=asyncio.run(i.refresh());assert r['sources']['NewsAPI']=='failed';d=view(i.store);assert d['articles']==[] and d['risk']['blocked']
