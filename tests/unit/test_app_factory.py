"""Unit tests for Bonus 1B: the application factory builds independent apps with no global state."""
import importlib.util

import pytest
from sqlalchemy import create_engine, text

import app.config as app_config
from app import create_app
from app.config import DevelopmentConfig, ProductionConfig, TestingConfig
from app.extensions import db
from app.models import Tag
from app.models.enums import TagCategory

STRONG_KEY = "f" * 16 + "7f3c9e2b1d4a6f8e0c5b9a7d3e1f2c4b"


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    """Each test starts with no factory-related variables, whatever the shell has."""
    for name in ("FLASK_CONFIG", "SECRET_KEY", "DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)


def _sqlite_url(path):
    return f"sqlite:///{path.as_posix()}"


def test_unknown_config_name_is_rejected():
    with pytest.raises(ValueError, match="Unknown FLASK_CONFIG"):
        create_app("staging")


def test_flask_config_variable_picks_the_config_when_no_name_is_given(monkeypatch, tmp_path):
    monkeypatch.setenv("FLASK_CONFIG", "testing")
    assert create_app(instance_path=tmp_path).config["CONFIG_NAME"] == "testing"


@pytest.mark.parametrize("name, expected", [
    ("development", {"DEBUG": True, "TESTING": False, "FORCE_HTTPS": False}),
    ("testing", {"DEBUG": False, "TESTING": True, "FORCE_HTTPS": False, "WTF_CSRF_ENABLED": False}),
    ("production", {"DEBUG": False, "TESTING": False, "FORCE_HTTPS": True, "SESSION_COOKIE_SECURE": True}),
])
def test_each_config_name_builds_its_own_settings(tmp_path, name, expected):
    app = create_app(name, overrides={"SECRET_KEY": STRONG_KEY}, instance_path=tmp_path)
    assert app.config["CONFIG_NAME"] == name
    for key, value in expected.items():
        assert app.config[key] == value, key


def test_environment_is_read_when_each_app_is_created_not_at_import(monkeypatch, tmp_path):
    """app.config is imported above, before these variables exist; each app still sees its own."""
    monkeypatch.setenv("DATABASE_URL", _sqlite_url(tmp_path / "first.db"))
    monkeypatch.setenv("SECRET_KEY", STRONG_KEY)
    first = create_app("production", instance_path=tmp_path)

    monkeypatch.setenv("DATABASE_URL", _sqlite_url(tmp_path / "second.db"))
    second = create_app("development", instance_path=tmp_path)

    assert first.config["SQLALCHEMY_DATABASE_URI"] == _sqlite_url(tmp_path / "first.db")
    assert second.config["SQLALCHEMY_DATABASE_URI"] == _sqlite_url(tmp_path / "second.db")
    assert first.config["SECRET_KEY"] == second.config["SECRET_KEY"] == STRONG_KEY


def test_default_database_lives_in_the_app_instance_folder(tmp_path):
    dev = create_app("development", instance_path=tmp_path / "dev_instance")
    prod = create_app("production", overrides={"SECRET_KEY": STRONG_KEY}, instance_path=tmp_path / "prod_instance")
    assert dev.config["SQLALCHEMY_DATABASE_URI"] == _sqlite_url(tmp_path / "dev_instance" / "dev.db")
    assert prod.config["SQLALCHEMY_DATABASE_URI"] == _sqlite_url(tmp_path / "prod_instance" / "prod.db")
    assert (tmp_path / "dev_instance").is_dir()


def test_testing_config_ignores_the_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", _sqlite_url(tmp_path / "real.db"))
    monkeypatch.setenv("SECRET_KEY", STRONG_KEY)
    app = create_app("testing", instance_path=tmp_path)
    assert app.config["SQLALCHEMY_DATABASE_URI"] == "sqlite:///:memory:"
    assert app.config["SECRET_KEY"] == TestingConfig.SECRET_KEY


def test_overrides_apply_to_one_app_and_leave_the_config_classes_unchanged(tmp_path):
    custom = create_app("testing", overrides={"WTF_CSRF_ENABLED": True, "FORCE_HTTPS": True},
                        instance_path=tmp_path)
    plain = create_app("testing", instance_path=tmp_path)

    assert custom.config["WTF_CSRF_ENABLED"] is True and custom.config["FORCE_HTTPS"] is True
    assert plain.config["WTF_CSRF_ENABLED"] is False and plain.config["FORCE_HTTPS"] is False
    assert TestingConfig.WTF_CSRF_ENABLED is False and TestingConfig.FORCE_HTTPS is False


def test_importing_config_does_not_read_the_environment(monkeypatch, tmp_path):
    """Load a fresh copy of config.py while the environment holds values; none may reach the classes."""
    monkeypatch.setenv("SECRET_KEY", STRONG_KEY)
    monkeypatch.setenv("DATABASE_URL", _sqlite_url(tmp_path / "from_env.db"))

    spec = importlib.util.spec_from_file_location("fresh_config", app_config.__file__)
    fresh = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fresh)   # a separate module: app.config itself is not touched

    for name in ("BaseConfig", "DevelopmentConfig", "ProductionConfig"):
        config_class = getattr(fresh, name)
        assert config_class.SECRET_KEY is None, name
        assert not hasattr(config_class, "SQLALCHEMY_DATABASE_URI"), name
    assert fresh.TestingConfig.SQLALCHEMY_DATABASE_URI == "sqlite:///:memory:"
    assert fresh.TestingConfig.SECRET_KEY == TestingConfig.SECRET_KEY
    assert DevelopmentConfig.SECRET_KEY is None and ProductionConfig.SECRET_KEY is None


def test_two_testing_apps_have_separate_databases(tmp_path):
    first = create_app("testing", instance_path=tmp_path)
    second = create_app("testing", instance_path=tmp_path)

    with first.app_context():
        db.create_all()
        db.session.add(Tag(name="OnlyInFirst", category=TagCategory.DOMAIN))
        db.session.commit()
        assert db.session.query(Tag).count() == 1

    with second.app_context():
        db.create_all()
        assert db.session.query(Tag).count() == 0
        db.session.remove()
        db.drop_all()

    with first.app_context():
        assert db.session.query(Tag).count() == 1
        db.session.remove()
        db.drop_all()


def test_sqlite_foreign_keys_are_on_for_the_app_engine_only(tmp_path):
    app = create_app("testing", instance_path=tmp_path)
    with app.app_context():
        with db.engine.connect() as conn:
            assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1

    # A SQLAlchemy engine created outside the factory is not changed by the app.
    outside = create_engine("sqlite://")
    with outside.connect() as conn:
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 0
    outside.dispose()


def test_extensions_are_not_bound_to_an_app_outside_an_app_context():
    with pytest.raises(RuntimeError):
        db.engine  # noqa: B018  (only bound inside an app context)
