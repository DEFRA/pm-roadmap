#!/bin/bash
# Boot the service. Every step and every failure is emitted as single-line JSON
# on stdout so the CDP log pipeline ingests it (plain text / stderr is not
# reliably captured), and a failed boot shows exactly which step died and why,
# instead of the container exiting silently.

log() { printf '{"log.level":"%s","logger":"entrypoint","message":"%s"}\n' "$1" "$2"; }

# run_step <name> <cmd...>: run a command, capture its combined output, and on
# failure emit that output as a JSON "detail" field and exit, so the deploy
# fails loudly and visibly instead of serving a broken app.
run_step() {
  local name="$1"; shift
  local out
  if ! out=$("$@" 2>&1); then
    printf '%s' "$out" | python -c 'import json,sys;print(json.dumps({"log.level":"error","logger":"entrypoint","message":sys.argv[1]+" failed","detail":sys.stdin.read()[-4000:]}))' "$name"
    exit 1
  fi
  log info "$name ok"
}

DB="$PWD/data/db.sqlite3"

log info "restoring litestream replica if present"
litestream restore -if-replica-exists -config litestream.yml "$DB" || log info "no replica to restore"

if [ -f "$DB" ]; then
  # Verify the restored file is a healthy SQLite database before serving it, so
  # a malformed replica fails the deploy here instead of 500-ing every request.
  integrity=$(python - "$DB" <<'PY'
import sqlite3, sys
try:
    print(sqlite3.connect(sys.argv[1]).execute("PRAGMA integrity_check").fetchone()[0])
except Exception as exc:
    print(f"error: {exc}")
PY
)
  if [ "$integrity" != "ok" ]; then
    log error "restored database failed integrity check: $integrity"
    exit 1
  fi
  log info "restored database integrity ok"
else
  log info "no database file after restore; starting from a fresh database"
fi

run_step migrate       python manage.py migrate --verbosity 0
run_step collectstatic python manage.py collectstatic --noinput --verbosity 0

log info "handing off to litestream replicate and web server"
exec litestream replicate --config ./litestream.yml -exec ./start-service.sh
