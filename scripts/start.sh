#!/bin/sh
set -eu
python -m app.migrate
python -m app.bootstrap
exec python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
