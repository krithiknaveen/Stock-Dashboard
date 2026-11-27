from datetime import datetime,time
from zoneinfo import ZoneInfo
import os
IST=ZoneInfo('Asia/Kolkata')
HOLIDAYS=set('2026-01-26 2026-03-03 2026-03-26 2026-03-31 2026-04-03 2026-04-14 2026-05-01 2026-05-28 2026-06-26 2026-09-14 2026-10-02 2026-10-20 2026-11-10 2026-11-24 2026-12-25'.split())
def session(now=None):
    now=(now or datetime.now(IST)).astimezone(IST); day=now.date().isoformat(); t=now.time()
    extra=set(os.getenv('NSE_EXTRA_HOLIDAYS','').split(',')); verified=now.year==2026
    if day in HOLIDAYS or day in extra: state='Holiday'
    elif day=='2026-11-08': state='Special session — verify exchange'
    elif now.weekday()>=5: state='Weekend'
    elif not verified: state='Calendar unverified'
    elif time(9,15)<=t<time(15,30): state='Scheduled open'
    elif time(9)<=t<time(9,15): state='Pre-open window'
    else: state='Scheduled closed'
    return {'state':state,'ist':now.isoformat(),'calendar_verified_year':2026,'note':'Regular NSE equity schedule only; exchange outages, circuit halts and revised holidays are not detected.'}
