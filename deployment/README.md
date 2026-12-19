# Deployment

Local setup is described in the [main README](../README.md). This page lists what changes in production.

## Configurations

The application factory `create_app(config_name, overrides=None, instance_path=None)` in
`src/app/__init__.py` builds a new app each time it is called. `config_name` (or `FLASK_CONFIG`,
default `development`) picks one of the classes in `src/app/config.py`:

| Config | Database | `SECRET_KEY` | Other settings |
|---|---|---|---|
| `development` | `DATABASE_URL`, else `<instance>/dev.db` | `SECRET_KEY`, else a random key per start | `DEBUG` on |
| `testing` | In-memory SQLite, a new empty one for every app | Fixed test key | `TESTING` on, CSRF off. Ignores `DATABASE_URL` and `SECRET_KEY`, so tests can never reach a real database |
| `production` | `DATABASE_URL`, else `<instance>/prod.db` | Required, 32+ characters, not a placeholder | Secure cookies, HTTPS redirect, HSTS, `ProxyFix` |

Settings are applied in this order, each step overriding the one before:

1. the config class defaults;
2. the environment (`SECRET_KEY`, `DATABASE_URL`), read when `create_app()` runs, not when
   `config.py` is imported;
3. `overrides`, a mapping for this one app only.

Nothing is stored at module level: `db`, `migrate` and `csrf` in `src/app/extensions.py` are
created unbound and attached in `create_app()`, and the SQLite pragmas (foreign keys, busy
timeout) are enabled on that app's engine only. So scripts and tests that need their own settings
pass them in, instead of changing the config classes or `os.environ`:

```python
app = create_app("testing", overrides={"SQLALCHEMY_DATABASE_URI": "sqlite:///tmp/test.db"})
```

`<instance>` is the repository's `instance/` folder unless `instance_path` is given.

## Environment variables

Copy [`.env.example`](.env.example) to `.env` (or set the variables in the hosting dashboard).

| Variable | Production value |
|---|---|
| `FLASK_CONFIG` | `production` |
| `SECRET_KEY` | A long random value. The app refuses to start in production without it. |
| `DATABASE_URL` | The PostgreSQL connection string from the host, e.g. `postgresql://user:pass@host:5432/db` |
| `ADMIN_USERNAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD` | The first administrator, used once by `seed.py` |

PostgreSQL needs a driver that is not in `requirements.txt` because development uses SQLite:

```bash
pip install psycopg2-binary
```

## Steps on the server

```bash
pip install -r requirements.txt
flask --app src/wsgi.py db upgrade      # create or update the tables
python deployment/seed.py               # first administrator + initial tags (safe to re-run)
```

Start the app with a production WSGI server instead of `flask run`, for example:

```bash
gunicorn --chdir src wsgi:app   # gunicorn is installed by requirements.txt
```

## What the production config does

- Session cookie is `Secure`, `HttpOnly` and `SameSite=Lax`.
- Plain HTTP requests are redirected to HTTPS (SRS 3.5.4). The app trusts the host's
  `X-Forwarded-Proto` header, so it must run behind the host's HTTPS proxy.
- Error pages never show stack traces; errors are written to the server log.
