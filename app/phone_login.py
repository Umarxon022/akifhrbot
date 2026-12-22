"""Opt-in Telegram Gateway delivery. Never return login codes to a requesting chat."""
import os
import secrets
import time
import uuid

import httpx
from sqlalchemy import delete, select, text, update
from .db import phone_challenges as challenges, users
from .phone_link import roster_matches, verified_number
from .security import encrypt, decrypt

TTL = 300


def enabled():
    return os.getenv('TELEGRAM_GATEWAY_ENABLED') == 'true' and bool(os.getenv('TELEGRAM_GATEWAY_TOKEN'))


def deliver(number, code):
    try:
        response = httpx.post('https://gatewayapi.telegram.org/sendVerificationMessage',
            headers={'Authorization':'Bearer '+os.environ['TELEGRAM_GATEWAY_TOKEN']},
            json={'phone_number':'+'+number,'code':code,'ttl':TTL},timeout=5)
        return response.is_success and response.json().get('ok') is True
    except (httpx.HTTPError, ValueError, AttributeError):
        return False


def request_code(c, sender, number):
    if not enabled():
        return 'confirm_phone'
    tg = str(sender)
    stamp = int(time.time())
    # Serialize the small clinic's send budget. Never retry a paid send automatically.
    if c.dialect.name=='postgresql':
        c.execute(text('SELECT pg_advisory_xact_lock(73649202)'))
    c.execute(delete(challenges).where(challenges.c.created<=stamp-86400))
    c.execute(update(challenges).where(challenges.c.created<=stamp-TTL,
              challenges.c.secret.is_not(None)).values(secret=None))
    if c.scalar(select(users.c.id).where(users.c.telegram_id==tg)):
        return 'confirm_phone'
    eid = roster_matches(c).get(number)
    if not eid:
        return 'check_phone'
    recent = c.execute(select(challenges.c.created,challenges.c.telegram_id,
                              challenges.c.employee_id)).all()
    relevant = [r for r in recent if r.telegram_id==tg or r.employee_id==eid]
    if (len(recent)>=100 or len(relevant)>=6 or
            sum(r.created>stamp-900 for r in relevant)>=3 or
            any(r.created>stamp-60 for r in relevant)):
        return 'check_phone'
    c.execute(update(challenges).where(challenges.c.telegram_id==tg).values(secret=None))
    code = f'{secrets.randbelow(1_000_000):06d}'
    sent = deliver(number,code)
    c.execute(challenges.insert().values(id=str(uuid.uuid4()),telegram_id=tg,
        employee_id=eid,created=stamp,secret=encrypt(number+'|'+code) if sent else None))
    return 'check_phone' if sent else 'confirm_phone'


def verify(c, sender, code):
    if not enabled():
        return None
    # Match the lock order used by phone and invitation enrollment.
    if c.dialect.name=='postgresql':
        c.execute(text('SELECT pg_advisory_xact_lock(73649202)'))
    tg = str(sender)
    item = c.execute(select(challenges).where(challenges.c.telegram_id==tg,
        challenges.c.secret.is_not(None),challenges.c.created>int(time.time())-TTL)
        .order_by(challenges.c.created.desc()).limit(1)).mappings().first()
    if not item:
        return None
    number, expected = decrypt(item['secret']).split('|')
    valid = secrets.compare_digest(expected,code)
    attempts = item['attempts']+1
    if not valid:
        c.execute(update(challenges).where(challenges.c.id==item['id']).values(
            attempts=attempts,secret=None if attempts>=5 else item['secret']))
        return None
    roster_matches(c)
    used = c.execute(update(challenges).where(challenges.c.id==item['id'],
        challenges.c.secret==item['secret'],challenges.c.created>int(time.time())-TTL)
        .values(secret=None))
    if used.rowcount!=1:
        return None
    return verified_number(c,sender,number,item['employee_id'])
