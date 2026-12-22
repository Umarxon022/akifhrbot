import base64, hashlib, hmac, json, os, secrets, time
from urllib.parse import parse_qsl
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from fastapi import HTTPException, Request
from sqlalchemy import select
from .db import users, sessions, employees

PRODUCTION = os.environ.get('APP_ENV', 'demo') == 'production'
def password_hash(password):
    if len(password) < 12: raise ValueError('Password must contain at least 12 characters')
    salt = secrets.token_hex(16)
    return salt + ':' + Scrypt(salt=salt.encode(), length=64, n=16384, r=8, p=1).derive(password.encode()).hex()
def verify_password(password, encoded):
    salt, digest = encoded.split(':')
    return hmac.compare_digest(Scrypt(salt=salt.encode(), length=64, n=16384, r=8, p=1).derive(password.encode()).hex(), digest)
def digest(token): return hashlib.sha256(token.encode()).hexdigest()
def cipher():
    key = os.environ.get('DATA_ENCRYPTION_KEY')
    if not key:
        if PRODUCTION: raise RuntimeError('DATA_ENCRYPTION_KEY required')
        key = base64.urlsafe_b64encode(hashlib.sha256(b'local-fictional-demo-only').digest()).decode()
    return Fernet(key.encode())
def encrypt(value): return cipher().encrypt(value.encode()).decode()
def decrypt(value): return cipher().decrypt(value.encode()).decode()
def session_token(request):
    return request.headers.get('x-mini-session', request.cookies.get('akif_session', ''))

def identity(request, conn):
    token = session_token(request)
    s = conn.execute(select(sessions).where(sessions.c.token == digest(token), sessions.c.expires > int(time.time()))).mappings().first()
    if not s: raise HTTPException(401, 'Authentication required')
    u = conn.execute(select(users).where(users.c.id == s['user_id'], users.c.active == 1)).mappings().first()
    if not u: raise HTTPException(401, 'Account inactive')
    if u['employee_id']:
        employee = conn.execute(select(employees).where(employees.c.id == u['employee_id'])).mappings().first()
        if not employee or employee['status'] in ('suspended', 'resigned', 'terminated'): raise HTTPException(403, 'Employee access revoked')
    if request.method not in ('GET', 'HEAD') and not hmac.compare_digest(request.headers.get('x-csrf-token', ''), s['csrf']):
        raise HTTPException(403, 'Invalid CSRF token')
    return dict(u), s['csrf']
def require(user, roles):
    if user['role'] not in roles: raise HTTPException(403, 'Permission denied')
def validate_telegram(init_data, bot_token, now=None):
    pairs = parse_qsl(init_data, keep_blank_values=True)
    if len(dict(pairs)) != len(pairs): raise ValueError('Duplicate fields')
    data = dict(pairs)
    provided = data.pop('hash', '')
    secret = hmac.new(b'WebAppData', bot_token.encode(), hashlib.sha256).digest()
    check = '\n'.join(f'{k}={v}' for k,v in sorted(data.items()))
    expected = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(provided, expected): raise ValueError('Invalid Telegram signature')
    age = (now or int(time.time())) - int(data.get('auth_date', 0))
    if not 0 <= age <= 300: raise ValueError('Expired Telegram authentication')
    return json.loads(data['user'])
