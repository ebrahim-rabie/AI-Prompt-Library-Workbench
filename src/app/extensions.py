"""Flask extensions, created unbound here and attached to each app in create_app().

Nothing in this module holds an app, an engine or a connection: db, migrate and csrf
only keep per-app state after init_app(app), so the factory can build several
independent apps (for example one per test) in the same process.
"""
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import MetaData, event

# Stable constraint names so Alembic migrations work the same on SQLite and PostgreSQL.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

db = SQLAlchemy(metadata=MetaData(naming_convention=NAMING_CONVENTION))
migrate = Migrate()
csrf = CSRFProtect()


def _enable_sqlite_foreign_keys(dbapi_connection, connection_record):
    """SQLite ignores foreign keys unless this pragma is set on every connection."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA busy_timeout=15000")
    cursor.close()


def init_sqlite_pragmas(app):
    """Turn on the SQLite pragmas for this app's engines only.

    Called by create_app() after db.init_app(app), which creates the engines. Listening on
    each engine (not on every Engine class-wide) keeps other apps and other SQLAlchemy
    engines in the process untouched.
    """
    with app.app_context():
        for engine in db.engines.values():
            if engine.dialect.name == "sqlite" and not event.contains(
                    engine, "connect", _enable_sqlite_foreign_keys):
                event.listen(engine, "connect", _enable_sqlite_foreign_keys)
