"""Administrative CLI: provision a securely delivered TOTP secret for an existing user."""
import os
import pyotp
from sqlalchemy import select, update, delete
from .db import engine, users, sessions
from .security import encrypt

def provision():
    email=os.environ['MFA_USER_EMAIL'].lower(); secret=os.environ['MFA_TOTP_SECRET']
    pyotp.TOTP(secret).now() # Validate before persisting; never print.
    with engine.begin() as c:
        user=c.execute(select(users).where(users.c.email==email)).mappings().first()
        if not user: raise ValueError('Account not found')
        c.execute(update(users).where(users.c.id==user['id']).values(totp=encrypt(secret)))
        c.execute(delete(sessions).where(sessions.c.user_id==user['id']))
if __name__=='__main__': provision()
