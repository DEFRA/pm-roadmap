#!/bin/sh
set -eu

# Ensure an admin user exists when a password is provided (one-off at boot).
if [ -n "${DJANGO_SUPERUSER_PASSWORD:-}" ]; then
  export DJANGO_SUPERUSER_USERNAME=admin
  export DJANGO_SUPERUSER_EMAIL=admin@example.com
  python manage.py createsuperuser --noinput --verbosity 0 || true
fi

# Serve under gunicorn (not the Django dev server) so all server output is
# ECS-formatted JSON on stdout, as the CDP log pipeline requires.
exec gunicorn config.wsgi:application --config gunicorn.conf.py
