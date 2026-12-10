"""Load local .env values without shell execution; hosted environment takes precedence."""
import os
from pathlib import Path


def load_local_env(path=None):
    source=Path(path) if path is not None else Path(__file__).resolve().parent.parent / '.env'
    if not source.is_file():
        return
    for line in source.read_text().splitlines():
        line=line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key,value=line.split('=',1)
        key=key.strip();value=value.strip()
        if not key.isidentifier():
            continue
        if len(value)>=2 and value[0]==value[-1] and value[0] in ('"',"'"):
            value=value[1:-1]
        os.environ.setdefault(key,value)
