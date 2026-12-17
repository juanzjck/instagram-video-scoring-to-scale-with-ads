#!/bin/sh
# Fill an empty working folder from Postgres + S3, then serve. The app syncs changes back itself.
set -e
cd "$APP_ROOT"
python scripts/storage.py restore
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
