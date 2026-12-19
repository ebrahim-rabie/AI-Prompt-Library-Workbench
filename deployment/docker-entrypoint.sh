#!/bin/sh
set -eu

# Run migrations and idempotent seeding automatically when starting the web server.
if [ "${1:-}" = "gunicorn" ]; then
    flask --app src/wsgi.py db upgrade
    python deployment/seed.py
fi

exec "$@"
