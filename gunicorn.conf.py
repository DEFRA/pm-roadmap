"""Gunicorn configuration for the CDP deployment.

The service runs under gunicorn rather than Django's development server so that
every line the container writes to stdout is ECS-formatted JSON, which is what
the CDP log pipeline expects.

Gunicorn's startup/error/access output is emitted through its ``gunicorn.error``
and ``gunicorn.access`` loggers. The master process logs its startup lines
("Starting gunicorn", "Listening at", …) before any worker runs Django's
``setup()``, so we configure those loggers here with the same ``ecs_logging``
formatter used in ``config/settings.py`` rather than relying on Django alone.
"""
import os

# Bind to the same port the container has always exposed (overridable for local
# use). 0.0.0.0 so the container health check and the load balancer can reach it.
bind = f"0.0.0.0:{os.getenv('PORT', '8085')}"

# The app is backed by a single SQLite file that Litestream replicates. Keep a
# SINGLE worker so there is exactly one writer process: multiple worker
# processes writing the same SQLite file under Litestream is what corrupted the
# database. For more concurrency prefer threads within this one worker
# (e.g. GUNICORN_THREADS) over additional processes. Overridable via
# WEB_CONCURRENCY if that model ever changes (e.g. a move off SQLite).
workers = int(os.getenv("WEB_CONCURRENCY", "1"))
threads = int(os.getenv("GUNICORN_THREADS", "4"))
timeout = int(os.getenv("GUNICORN_TIMEOUT", "30"))

# Send access and error logs to stdout/stderr so the container captures them.
accesslog = "-"
errorlog = "-"
# Upper-cased because Python's logging rejects lower-case level names.
loglevel = os.getenv("LOG_LEVEL", "info").lower()
_level = loglevel.upper()

# Format gunicorn's own logs as ECS JSON (matching config/settings.py LOGGING).
logconfig_dict = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "ecs": {
            "()": "ecs_logging.StdlibFormatter",
            "ensure_ascii": False,
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "ecs",
        },
    },
    "root": {"handlers": ["console"], "level": _level},
    "loggers": {
        "gunicorn.error": {"handlers": ["console"], "level": _level, "propagate": False},
        "gunicorn.access": {"handlers": ["console"], "level": _level, "propagate": False},
    },
}
