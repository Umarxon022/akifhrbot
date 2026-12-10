"""Initial idempotent schema migration; run explicitly before starting a service."""
from sqlalchemy import inspect, text
from .db import engine, meta

def migrate():
    with engine.begin() as c:
        c.execute(text('CREATE TABLE IF NOT EXISTS schema_versions (version INTEGER PRIMARY KEY)'))
        version=c.execute(text('SELECT MAX(version) FROM schema_versions')).scalar() or 0
        if version < 1:
            meta.create_all(c)
            c.execute(text('INSERT INTO schema_versions(version) VALUES (1)'))
if __name__ == '__main__': migrate()
