"""Create the first owner with credentials supplied securely through environment variables."""
import os, uuid
from sqlalchemy import select
from .db import engine, users
from .security import password_hash, encrypt, PRODUCTION

def bootstrap():
    email=os.environ.get('ADMIN_EMAIL'); password=os.environ.get('ADMIN_PASSWORD'); totp=os.environ.get('ADMIN_TOTP_SECRET')
    if not email or not password: return
    if PRODUCTION and not totp: raise RuntimeError('ADMIN_TOTP_SECRET required for production administrator')
    with engine.begin() as c:
        if c.execute(select(users.c.id).where(users.c.role=='owner')).first(): return
        c.execute(users.insert().values(id=str(uuid.uuid4()),email=email.lower(),name=os.environ.get('ADMIN_NAME','AKIF administrator'),password=password_hash(password),role='owner',totp=encrypt(totp) if totp else None,active=1))
if __name__ == '__main__': bootstrap()
