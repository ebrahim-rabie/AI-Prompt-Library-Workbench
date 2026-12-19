"""Unit tests for Bonus 1A: controllers grouped into domain-based Blueprint sub-packages."""
import pkgutil
from importlib import import_module
from pathlib import Path

import pytest
from flask import Blueprint

from app import create_app
from app.controllers import DOMAIN_PACKAGES

CONTROLLERS_DIR = Path(import_module("app.controllers").__file__).parent
TEMPLATES_DIR = CONTROLLERS_DIR.parent / "templates"


@pytest.fixture
def plain_app():
    """The real app without the test-only probe Blueprint that conftest adds."""
    return create_app("testing")


def _package_of(blueprint):
    """'app.controllers.admin.tag_controller' -> 'admin'."""
    parts = blueprint.import_name.split(".")
    assert parts[:2] == ["app", "controllers"], blueprint.import_name
    return parts[2]


def _package_serving(app, path, method):
    endpoint, _ = app.url_map.bind("localhost").match(path, method=method)
    return _package_of(app.blueprints[endpoint.split(".")[0]])


def test_the_five_domains_are_defined():
    assert set(DOMAIN_PACKAGES) == {"auth", "prompts", "discovery", "community", "admin"}


def test_every_registered_blueprint_comes_from_a_domain_package(plain_app):
    for name, blueprint in plain_app.blueprints.items():
        assert _package_of(blueprint) in DOMAIN_PACKAGES, f"{name} is outside the domain packages"


@pytest.mark.parametrize("domain", DOMAIN_PACKAGES)
def test_each_package_lists_exactly_its_own_blueprints(plain_app, domain):
    listed = {bp.name for bp in import_module(f"app.controllers.{domain}").BLUEPRINTS}
    registered_here = {name for name, bp in plain_app.blueprints.items() if _package_of(bp) == domain}
    assert listed, f"{domain} has no Blueprints"
    assert listed == registered_here


@pytest.mark.parametrize("domain", DOMAIN_PACKAGES)
def test_every_blueprint_defined_in_a_package_is_registered(plain_app, domain):
    """A Blueprint missing from BLUEPRINTS would silently lose all of its routes."""
    package = import_module(f"app.controllers.{domain}")
    for module_info in pkgutil.iter_modules(package.__path__):
        module = import_module(f"{package.__name__}.{module_info.name}")
        for value in vars(module).values():
            if isinstance(value, Blueprint) and value.import_name == module.__name__:
                assert plain_app.blueprints.get(value.name) is value, (
                    f"{module.__name__} defines Blueprint '{value.name}' but it is not registered"
                )


def test_no_controller_module_is_left_at_the_top_level():
    top_level = {path.name for path in CONTROLLERS_DIR.glob("*.py")}
    assert top_level == {"__init__.py", "errors.py"}


def test_admin_urls_are_served_only_by_the_admin_package(plain_app):
    admin_rules = [rule for rule in plain_app.url_map.iter_rules() if rule.rule.startswith("/admin")]
    assert admin_rules, "expected admin routes"
    for rule in admin_rules:
        blueprint = plain_app.blueprints[rule.endpoint.split(".")[0]]
        assert _package_of(blueprint) == "admin", rule.rule


@pytest.mark.parametrize("path, method", [
    ("/register", "GET"),
    ("/login", "GET"),
    ("/logout", "POST"),
    ("/profile", "GET"),
])
def test_account_urls_are_served_by_the_auth_package(plain_app, path, method):
    assert _package_serving(plain_app, path, method) == "auth"


@pytest.mark.parametrize("domain", DOMAIN_PACKAGES)
def test_each_domain_has_its_own_template_folder(domain):
    folder = TEMPLATES_DIR / domain
    assert folder.is_dir()
    assert any(folder.rglob("*.html"))
