"""Employee-specific, single-use onboarding codes. No Telegram identity is preselected."""
import re
import secrets
import time
from datetime import datetime, timezone, timedelta
from sqlalchemy import select, delete, func
from .db import employees, users, employee_invites, audit
from .security import encrypt, decrypt, digest
from .phone_link import attach, roster_matches

ACTIVE = ('active','sick','leave','probation')


def cancel(c, eid):
    c.execute(delete(employee_invites).where(employee_invites.c.employee_id == eid))


def issue(c, eid, replace=False):
    # Caller locks the employee before issuing, replacing or redeeming a code.
    now = int(time.time())
    item = c.execute(select(employee_invites).where(
        employee_invites.c.employee_id==eid)).mappings().first()
    if item and item['expires']>now and not replace:
        return dict(code=decrypt(item['secret']), expires=item['expires'])
    cancel(c,eid)
    code = f'{secrets.randbelow(10**12):012d}'
    while code.startswith('998'):
        code = f'{secrets.randbelow(10**12):012d}'
    expires = now + 7*86400
    c.execute(employee_invites.insert().values(employee_id=eid,
        code_hash=digest(code), secret=encrypt(code), expires=expires))
    return dict(code=code, expires=expires)


def redeem(c, tg, value):
    code = re.sub(r'[\s-]', '', value)
    if not re.fullmatch('[0-9]{12}',code):
        return None
    cutoff = (datetime.now(timezone.utc)-timedelta(minutes=15)).isoformat()
    attempts = c.scalar(select(func.count()).select_from(audit).where(
        audit.c.action=='invite_failed', audit.c.actor==str(tg), audit.c.at>=cutoff))
    if attempts >= 5:
        return 'limited'
    match = employee_invites.c.code_hash==digest(code)
    eid = c.scalar(select(employee_invites.c.employee_id).where(match))
    if not eid or eid in roster_matches(c).values():
        return None
    emp = c.execute(select(employees).where(employees.c.id==eid,
        employees.c.status.in_(ACTIVE))).mappings().first()
    if not emp or c.scalar(select(users.c.id).where(users.c.telegram_id==str(tg))):
        return None
    accounts = c.execute(select(users).where(users.c.employee_id==eid,
        users.c.role=='employee').with_for_update()).mappings().all()
    if len(accounts)>1 or (accounts and (not accounts[0]['active'] or accounts[0]['telegram_id'])):
        return None
    consumed = c.execute(delete(employee_invites).where(match,
        employee_invites.c.employee_id==eid, employee_invites.c.expires>int(time.time())))
    if consumed.rowcount!=1:
        return None
    return attach(c, emp, accounts[0] if accounts else None, str(tg))
