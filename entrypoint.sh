#!/bin/bash
# Fail the container boot loudly on any error, rather than starting the web
# server on top of a broken database and serving 500s to every request.
set -eo pipefail

DB="$PWD/data/db.sqlite3"

# Restore the latest replica if one exists. A missing replica is fine (first
# run / deliberately cleared) — the app then starts from a fresh migrated DB.
litestream restore -if-replica-exists -config litestream.yml "$DB" || true

# If a database was restored, verify it is not corrupt before we serve it. A
# malformed restore must fail the deploy here so CDP's health check catches it,
# instead of surfacing as "database disk image is malformed" on every request.
if [ -f "$DB" ]; then
  python - "$DB" <<'PY'
import sqlite3, sys
db = sys.argv[1]
try:
    result = sqlite3.connect(db).execute("PRAGMA integrity_check").fetchone()[0]
except Exception as exc:  # unreadable / not a database
    sys.stderr.write(f"restored database could not be opened: {exc}\n")
    sys.exit(1)
if result != "ok":
    sys.stderr.write(f"restored database failed integrity check: {result}\n")
    sys.exit(1)
PY
fi

# Quiet so success prints nothing (the CDP log pipeline wants JSON only); with
# `set -e` a real failure still aborts the boot.
python manage.py migrate --verbosity 0
python manage.py collectstatic --noinput --verbosity 0
exec litestream replicate --config ./litestream.yml -exec ./start-service.sh
