"""Telegram self-contact enrollment. Keep roster phone numbers encrypted at rest."""
import re
import secrets
import uuid
from collections import Counter
from sqlalchemy import delete, select, update
from .db import employees, links, sessions, settings, telegram_pairings, users, phone_challenges
from .security import decrypt, password_hash


def normalize(value, *, local=True):
    if not isinstance(value, str) or not re.fullmatch(r'\+?[0-9 ()-]+', value.strip()):
        return None
    digits = re.sub('[^0-9]', '', value)
    if local and len(digits) == 9 and '+' not in value:
        digits = '998' + digits
    return digits if re.fullmatch('998[0-9]{9}', digits) else None


def require_manual(c, eid):
    key = 'manual_pair:' + eid
    if not c.execute(select(settings.c.key).where(settings.c.key == key)).first():
        c.execute(settings.insert().values(key=key, value='1'))


def eligible(c, rows):
    """Count duplicates across the whole roster, including inactive employees."""
    numbers = {e['id']: normalize(e['phone']) for e in rows}
    counts = Counter(numbers.values())
    blocked = {key.split(':',1)[1] for key in c.execute(select(settings.c.key).where(
        settings.c.key.startswith('manual_pair:'))).scalars()}
    accounts = list(c.execute(select(users.c.employee_id, users.c.active, users.c.telegram_id)
                              .where(users.c.role == 'employee')))
    repeated = Counter(a.employee_id for a in accounts)
    blocked.update(a.employee_id for a in accounts
                   if not a.active or a.telegram_id or repeated[a.employee_id] > 1)
    return {numbers[e['id']]: e['id'] for e in rows
            if numbers[e['id']] and counts[numbers[e['id']]] == 1 and e['id'] not in blocked
            and e['status'] in ('active','leave','sick','probation')}


def roster_matches(c):
    rows = [dict(r) for r in c.execute(select(employees.c.id, employees.c.status,
            employees.c.phone).order_by(employees.c.id).with_for_update()).mappings()]
    for row in rows:
        row['phone'] = decrypt(row['phone']) if row['phone'] else ''
    return eligible(c, rows)


def attach(c, employee, account, tg):
    if account:
        key = account['id']
        c.execute(update(users).where(users.c.id == key).values(telegram_id=tg))
    else:
        key = str(uuid.uuid4())
        c.execute(users.insert().values(id=key, employee_id=employee['id'],
            name=employee['name'], role='employee', telegram_id=tg,
            email=key+'@telegram.invalid', password=password_hash(secrets.token_urlsafe(32))))
    c.execute(update(phone_challenges).where((phone_challenges.c.telegram_id==tg) |
              (phone_challenges.c.employee_id==employee['id'])).values(secret=None))
    c.execute(delete(telegram_pairings).where(telegram_pairings.c.telegram_id == tg))
    c.execute(delete(links).where(links.c.user_id == key))
    c.execute(delete(sessions).where(sessions.c.user_id == key))
    return key


def contact_number(message):
    sender = message['from']['id']
    contact = message.get('contact')
    if (not isinstance(contact, dict) or type(sender) is not int or sender <= 0
            or contact.get('user_id') != sender
            or any(k in message for k in ('forward_origin','forward_date','forward_from',
                                           'forward_sender_name','via_bot','sender_chat','is_automatic_forward'))):
        return None
    return normalize(contact.get('phone_number'), local=False)


def self_contact(c, message):
    sender = message['from']['id']
    number = contact_number(message)
    if not number:
        return None
    return verified_number(c, sender, number)


def verified_number(c, sender, number, expected_id=None):
    eid = roster_matches(c).get(number)
    if expected_id and expected_id != eid:
        return None
    if not eid or c.execute(select(users.c.id).where(users.c.telegram_id==str(sender))).first():
        return None
    employee = c.execute(select(employees).where(employees.c.id==eid)).mappings().one()
    accounts = c.execute(select(users).where(users.c.employee_id==eid,
                         users.c.role=='employee').with_for_update()).mappings().all()
    if len(accounts)>1 or (accounts and (not accounts[0]['active'] or accounts[0]['telegram_id'])):
        return None
    return attach(c, employee, accounts[0] if accounts else None, str(sender))
