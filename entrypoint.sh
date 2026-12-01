#!/bin/bash
litestream restore  -if-replica-exists -config litestream.yml $PWD/data/db.sqlite3 || true
# Run quiet so success prints nothing: these commands otherwise emit plain
# (non-JSON) lines the CDP log pipeline can't parse. A real failure still exits
# non-zero with a traceback on stderr.
python manage.py migrate --verbosity 0
python manage.py collectstatic --noinput --verbosity 0
exec litestream replicate --config ./litestream.yml -exec ./start-service.sh
