"""Free AKIF login codes, issued only after Telegram confirms the typed number."""
import secrets
import time
import uuid

from sqlalchemy import delete, select, text, update
from .db import phone_challenges as challenges, telegram_pairings as pending, users
from .phone_link import contact_number, roster_matches, verified_number
from .security import encrypt, decrypt

TTL = 300


def request_code(c, sender, number):
    tg = str(sender)
    stamp = int(time.time())
    c.execute(delete(pending).where((pending.c.telegram_id==tg) | (pending.c.expires<=stamp)))
    c.execute(delete(challenges).where((challenges.c.telegram_id==tg) | (challenges.c.created<=stamp-TTL)))
    c.execute(pending.insert().values(telegram_id=tg,code_hash=encrypt(number),expires=stamp+TTL))
    return 'confirm_phone'


def confirm(c, message):
    """None means direct contact sharing. Empty string means a failed typed-number check."""
    tg = str(message['from']['id'])
    stamp = int(time.time())
    item = c.execute(select(pending).where(pending.c.telegram_id==tg)).mappings().first()
    if not item:
        return None
    number = contact_number(message)
    if item['expires']<=stamp or not number or decrypt(item['code_hash'])!=number:
        return ''
    eid = roster_matches(c).get(number)
    if not eid or c.scalar(select(users.c.id).where(users.c.telegram_id==tg)):
        return ''
    current = c.scalar(select(pending.c.code_hash).where(pending.c.telegram_id==tg).with_for_update())
    if current!=item['code_hash']:
        return ''
    c.execute(delete(challenges).where(challenges.c.telegram_id==tg))
    code = f'{secrets.randbelow(1_000_000):06d}'
    c.execute(challenges.insert().values(id=str(uuid.uuid4()),telegram_id=tg,
        employee_id=eid,created=stamp,secret=encrypt(number+'|'+code)))
    return code


def verify(c, sender, code):
    # Serialize guesses so simultaneous submissions count toward the attempt limit.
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
