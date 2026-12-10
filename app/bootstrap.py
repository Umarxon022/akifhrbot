"""Create the first owner with credentials supplied securely through environment variables."""
import os, uuid
from sqlalchemy import select
from .db import engine, users
from .security import password_hash

def bootstrap():
    email=os.environ.get('ADMIN_EMAIL'); password=os.environ.get('ADMIN_PASSWORD')
    if not email or not password: return
    with engine.begin() as c:
        if c.execute(select(users.c.id).where(users.c.role=='owner')).first(): return
        c.execute(users.insert().values(id=str(uuid.uuid4()),email=email.lower(),name=os.environ.get('ADMIN_NAME','AKIF administrator'),password=password_hash(password),role='owner',active=1))
if __name__ == '__main__': bootstrap()
