"""Deterministic report/notification generation; safe dry delivery by default."""
import json, os, uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import httpx
from sqlalchemy import select, update, func
from .db import *
from .main import notify, uid, dump

def run():
    dt=datetime.now(ZoneInfo('Asia/Tashkent')); day=dt.date().isoformat()
    with engine.begin() as c:
        for r in c.execute(select(records).where(records.c.kind.in_(['shifts','tasks','documents']),records.c.employee_id.is_not(None))).mappings():
            if r['status'] in ('completed','archived','cancelled'): continue
            data=json.loads(r['data']); due=r['date']<=day
            if r['kind']=='shifts':
                start=datetime.fromisoformat(data['start']); due=dt<=start<=dt+timedelta(hours=1)
            if due: notify(c,r['employee_id'],r['title']+' · '+r['date'],r['id']+day)
        if dt.hour in (9,18):
            key=f'daily-{day}-{dt.hour}'
            if not c.execute(select(records.c.id).where(records.c.id==key)).first():
                summary={'date':day,'employees':c.execute(select(func.count()).select_from(employees).where(employees.c.status=='active')).scalar(),'present':c.execute(select(func.count()).select_from(attendance).where(attendance.c.day==day)).scalar(),'pending_requests':c.execute(select(func.count()).select_from(records).where(records.c.kind=='requests',records.c.status.in_(['pending','review']))).scalar()}
                c.execute(records.insert().values(id=key,kind='reports',employee_id=None,title='Kunlik HR hisoboti',status='completed',date=day,data=dump(summary),created_by='scheduler',created_at=now(),version=1))
    if os.environ.get('NOTIFICATIONS_ENABLED')!='true': return
    token=os.environ.get('TELEGRAM_BOT_TOKEN')
    if not token: return
    with engine.begin() as c:
        jobs=list(c.execute(select(notifications).where(notifications.c.status=='pending',notifications.c.attempts<5).with_for_update(skip_locked=True).limit(30)).mappings())
        for job in jobs:
            user=c.execute(select(users).where(users.c.id==job['user_id'],users.c.active==1)).mappings().first()
            if not user or not user['telegram_id']: continue
            try:
                response=httpx.post(f'https://api.telegram.org/bot{token}/sendMessage',json={'chat_id':user['telegram_id'],'text':job['text']},timeout=15)
                ok=response.status_code==200 and response.json().get('ok')
            except Exception: ok=False
            c.execute(update(notifications).where(notifications.c.id==job['id']).values(status='sent' if ok else 'pending',attempts=job['attempts']+1,last_error=None if ok else 'Telegram delivery failed'))
if __name__=='__main__': run()
