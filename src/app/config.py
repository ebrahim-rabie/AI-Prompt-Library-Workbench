"""Application configuration classes (Design 3.3, NFR-02).

Pick one with the FLASK_CONFIG environment variable, or pass its name to create_app():

    development  DEBUG on, SQLite file <instance>/dev.db unless DATABASE_URL is set,
                 random SECRET_KEY when none is given.
    testing      In-memory SQLite and a fixed SECRET_KEY, CSRF off. Ignores the environment,
                 so tests can never reach a real database.
    production   SECRET_KEY (32+ characters) required, DATABASE_URL or <instance>/prod.db,
                 secure cookies and HTTPS redirects.

The classes hold only fixed defaults. Values from the environment (SECRET_KEY,
DATABASE_URL) are read by from_environment() when create_app() runs, not when this
module is imported, so every app built by the factory sees the settings of its own call.
"""
import os
from datetime import timedelta
from pathlib import Path

# Repository root: src/app/config.py -> parents[2]
BASE_DIR = Path(__file__).resolve().parents[2]
# Default instance folder; create_app(instance_path=...) can use another one.
INSTANCE_DIR = BASE_DIR / "instance"


def _database_url(default, environ=None):
    environ = os.environ if environ is None else environ
    # An empty DATABASE_URL= line in .env means "use the default", not an empty URL.
    url = environ.get("DATABASE_URL") or default
    # Some hosts still hand out the old "postgres://" scheme, which SQLAlchemy rejects.
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    return url


# Values that must never be used as a real SECRET_KEY (placeholders from docs and examples).
PLACEHOLDER_SECRET_KEYS = {"change-me", "changeme", "secret", "dev", "dev-only-insecure-key"}
MIN_PRODUCTION_SECRET_LENGTH = 32


class BaseConfig:
    # No hard-coded fallback: from_environment() reads SECRET_KEY when the app is created,
    # create_app() generates a random key for development and refuses to start in
    # production without a strong one.
    SECRET_KEY = None
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # SQLite file used under the instance folder when DATABASE_URL is not set.
    DATABASE_FILE = None

    # Reject request bodies over 1 MB (the largest real field is a 5,000-character template).
    MAX_CONTENT_LENGTH = 1024 * 1024

    # Sessions (FR-02): signed cookie, ended after 60 minutes without activity.
    SESSION_INACTIVITY_TIMEOUT = timedelta(minutes=60)
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=60)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    # Lockout (FR-02): 5 wrong passwords in a row lock the account for 15 minutes.
    LOGIN_MAX_FAILED_ATTEMPTS = 5
    LOGIN_LOCK_DURATION = timedelta(minutes=15)

    # HTTPS (SRS 3.5.4): only enforced in production.
    FORCE_HTTPS = False

    WTF_CSRF_TIME_LIMIT = None

    @classmethod
    def from_environment(cls, environ, instance_path):
        """Settings taken from the environment, read each time create_app() runs.

        environ is a mapping such as os.environ; instance_path is the app's instance folder.
        """
        settings = {}
        if environ.get("SECRET_KEY"):
            settings["SECRET_KEY"] = environ["SECRET_KEY"]
        if cls.DATABASE_FILE:
            default = f"sqlite:///{(Path(instance_path) / cls.DATABASE_FILE).as_posix()}"
            settings["SQLALCHEMY_DATABASE_URI"] = _database_url(default, environ)
        return settings


class DevelopmentConfig(BaseConfig):
    DEBUG = True
    DATABASE_FILE = "dev.db"


class TestingConfig(BaseConfig):
    TESTING = True
    SECRET_KEY = "test-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = False

    @classmethod
    def from_environment(cls, environ, instance_path):
        # Tests never read SECRET_KEY or DATABASE_URL, so a stray DATABASE_URL in the
        # shell cannot point the test suite at a real database.
        return {}


class ProductionConfig(BaseConfig):
    DATABASE_FILE = "prod.db"
    SESSION_COOKIE_SECURE = True
    PREFERRED_URL_SCHEME = "https"
    FORCE_HTTPS = True


CONFIGS = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
