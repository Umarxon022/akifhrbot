"""Initial idempotent schema migration; run explicitly before starting a service."""
from sqlalchemy import inspect, text
from .db import engine, meta, telegram_updates, telegram_pairings, employee_invites, phone_challenges

def migrate():
    with engine.begin() as c:
        if c.dialect.name == 'postgresql':
            c.execute(text('SELECT pg_advisory_xact_lock(73649201)'))
        c.execute(text('CREATE TABLE IF NOT EXISTS schema_versions (version INTEGER PRIMARY KEY)'))
        version=c.execute(text('SELECT MAX(version) FROM schema_versions')).scalar() or 0
        if version < 1:
            meta.create_all(c)
            c.execute(text('INSERT INTO schema_versions(version) VALUES (1)'))
        if version < 2:
            telegram_updates.create(c, checkfirst=True)
            c.execute(text('INSERT INTO schema_versions(version) VALUES (2)'))
        if version < 3:
            telegram_pairings.create(c, checkfirst=True)
            c.execute(text('INSERT INTO schema_versions(version) VALUES (3)'))
        if version < 4:
            employee_invites.create(c, checkfirst=True)
            c.execute(telegram_pairings.delete())
            c.execute(text('INSERT INTO schema_versions(version) VALUES (4)'))
        if version < 5:
            phone_challenges.create(c, checkfirst=True)
            c.execute(text('INSERT INTO schema_versions(version) VALUES (5)'))
if __name__ == '__main__': migrate()
