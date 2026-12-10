"""Encrypted portable backup / empty-database restore. Protect the encryption key separately."""
import argparse, json
from pathlib import Path
from sqlalchemy import select
from .db import engine, meta
from .security import cipher

def backup(db_engine, output):
    snapshot={}
    with db_engine.connect() as c:
        for table in meta.sorted_tables:
            snapshot[table.name]=[dict(r) for r in c.execute(select(table)).mappings()]
    Path(output).write_bytes(cipher().encrypt(json.dumps(snapshot).encode()))
    Path(output).chmod(0o600)

def restore(db_engine, source):
    snapshot=json.loads(cipher().decrypt(Path(source).read_bytes()))
    with db_engine.begin() as c:
        for table in meta.sorted_tables:
            if c.execute(select(table).limit(1)).first(): raise ValueError('Restore target must be empty')
        for table in meta.sorted_tables:
            if snapshot.get(table.name): c.execute(table.insert(),snapshot[table.name])

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('action',choices=['backup','restore']);parser.add_argument('path');args=parser.parse_args()
    (backup if args.action=='backup' else restore)(engine,args.path)
