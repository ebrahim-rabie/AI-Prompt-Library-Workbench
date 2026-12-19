# Bonus Deliverables Draft — Mohamed Tamer (`202402014`)

**Branches:**
- `bonus/blueprints` — Item 1A: Project-Wide Modularization with Flask Blueprints
- `bonus/app-factory` — Item 1B: Application Factory Pattern without global state

---

## 1. Item 1A: Domain-Based Blueprint Sub-Packages (For Bonus Report)

### 1.1 Before
`src/app/controllers/` was a flat folder of 15 controller modules (`auth_controller.py`,
`tag_controller.py`, ...). `create_app()` imported each Blueprint by hand and registered it in a
15-line list, so every new feature edited the factory. Templates were partly grouped
(`auth/`, `admin/`, `prompts/`) and partly loose (`search.html`, `editor.html`, `profile.html`, ...).

### 1.2 After
The controllers are split into five domain sub-packages. Each package's `__init__.py` lists its
Blueprints in `BLUEPRINTS`, and its views sit in the matching folder under `templates/`:

| Package | Controllers (Blueprint name) | Requirements | Views |
|---|---|---|---|
| `controllers/auth/` | `auth_controller` (`auth`), `profile_controller` (`profile`) | FR-01 to FR-03 | `templates/auth/` |
| `controllers/prompts/` | `prompt_controller` (`prompts`), `version_controller` (`versions`), `fork_controller` (`forks`), `workbench_controller` (`workbench`), `workbench_preset_controller` (`workbench_presets`) | FR-04 to FR-08, FR-12 to FR-14, FR-22 | `templates/prompts/` |
| `controllers/discovery/` | `search_controller` (`search`), `discovery_controller` (`discovery`), `page_controller` (`pages`) | FR-09 to FR-11, FR-23 | `templates/discovery/` |
| `controllers/community/` | `collection_controller` (`collections`), `feedback_controller` (`feedback`), `report_controller` (`reports`) | FR-15 to FR-18 | `templates/community/` |
| `controllers/admin/` | `tag_controller` (`tags`), `moderation_controller` (`moderation`) | FR-19, FR-20 | `templates/admin/` |

`controllers/errors.py` stays at the top level because the error pages serve the whole application.
Shared view pieces stay in `templates/partials/` (`_alerts.html`, `_forms.html`) and
`templates/errors/`.

`create_app()` now makes one call, `register_blueprints(app)`, defined in
`controllers/__init__.py`. It walks `DOMAIN_PACKAGES = ("discovery", "auth", "prompts",
"community", "admin")` and registers each package's `BLUEPRINTS`.

### 1.3 What did not change
- **URLs and endpoint names.** All 48 routes keep the same rule, endpoint and HTTP methods, so no
  `url_for(...)` call, link, form or test had to change. This was checked by diffing the full URL map
  before and after the refactor.
- **Route logic.** The controller files were moved with `git mv`; only their relative imports and
  template paths changed.
- **MVC layering.** Models and services are untouched, and views stay in `templates/` rather than
  inside the controller packages, so the Model / View / Controller folders from the Design document
  remain separate.

### 1.4 Tests
`tests/unit/test_blueprint_packages.py` (23 tests) checks that:
- the five domains are defined, and every registered Blueprint comes from one of them;
- each package's `BLUEPRINTS` lists exactly the Blueprints of that package;
- every Blueprint defined in a controller module is registered (a Blueprint left out of
  `BLUEPRINTS` would otherwise lose all its routes without any error);
- no controller module is left at the top level of `controllers/`;
- all `/admin/...` URLs are served only by the `admin` package, and `/register`, `/login`,
  `/logout` and `/profile` by the `auth` package;
- each domain has its own template folder.

The full suite (424 tests) passes.

### 1.5 Trade-offs
**Pros**
- **Cohesion by domain.** Everything for one area of the system (for example all administrator
  features) is in one package, which matches the SRS feature groups and makes ownership clear.
- **Open/Closed registration.** Adding a feature to an existing domain means adding its Blueprint to
  that package's `BLUEPRINTS`; `create_app()` does not change.
- **Clear security boundary.** The `admin` package holds every administrator route, so a reviewer can
  check `require_admin` in one place, and a test now enforces that no admin URL lives elsewhere.
- **Fewer merge conflicts.** Team members working in different domains edit different packages and
  template folders instead of the same flat folder and the same registration list.

**Cons**
- **Deeper imports.** Controllers now import services with `from ...services` (three dots), and one
  cross-domain import exists: `community` controllers reuse `render_prompt_details` from
  `discovery.search_controller`, because rating, review and report errors re-render the prompt
  details page.
- **Lazy import in the registry.** `register_blueprints()` imports the packages inside the function,
  because the controllers import `PROMPT_URL` / `REVIEW_URL` from `controllers/__init__.py`; a
  top-level import would be circular.
- **Flat endpoint names kept on purpose.** Nested Blueprints (`admin.tags.list_tags`) would mirror the
  packages in URLs and endpoints too, but would rename every endpoint and touch every template and
  test. Keeping the existing names made the refactor safe to verify; the grouping is expressed by the
  packages, not by the endpoint names.

---

## 2. Item 1B: Application Factory without Global State (For Bonus Report)

### 2.1 Before
`create_app(config_name)` already built the app and bound `db`, `migrate` and `csrf` with
`init_app()`, but three pieces of global state were still coupled to it:

1. **Settings frozen at import.** `BaseConfig.SECRET_KEY` and every `SQLALCHEMY_DATABASE_URI` were
   class attributes computed from `os.environ` when `config.py` was first imported. Changing the
   environment later had no effect, and two apps in one process could not have different settings.
2. **A process-wide SQLite listener.** `@event.listens_for(Engine, "connect")` in `extensions.py`
   ran on *every* SQLAlchemy engine in the process, not only on the app's engine.
3. **No per-app settings.** To use their own database or to switch CSRF/HTTPS on, 8 tests
   monkeypatched the shared config classes (`TestingConfig`, `ProductionConfig`,
   `DevelopmentConfig`), and `seed_perf.py` and the NFR-01 load test wrote `DATABASE_URL` into
   `os.environ` before building the app.

### 2.2 After
- **`create_app(config_name=None, overrides=None, instance_path=None)`** layers the settings for
  each new app: config class defaults, then the environment, then `overrides` for this app only.
- **Config classes hold only fixed defaults.** Each has a `from_environment(environ, instance_path)`
  classmethod that `create_app()` calls, so `SECRET_KEY` and `DATABASE_URL` are read per app, and
  the default SQLite file (`dev.db` / `prod.db`) is placed in that app's instance folder.
- **`TestingConfig.from_environment()` returns nothing.** Tests always get a fresh in-memory database
  and a fixed key, even if the shell has a real `DATABASE_URL`.
- **`init_sqlite_pragmas(app)`** attaches the foreign-key and busy-timeout pragmas to the app's own
  engines, right after `db.init_app(app)` creates them.
- **Callers use `overrides`.** The 8 tests and the two scripts no longer patch classes or
  `os.environ`. The three configs are documented in `deployment/README.md` ("Configurations").

### 2.3 Tests
`tests/unit/test_app_factory.py` (13 tests) checks that:
- an unknown config name is rejected and `FLASK_CONFIG` picks the config when no name is given;
- each of the three configs gives its own settings;
- the environment is read when each app is created: two apps built after different
  `DATABASE_URL` values each keep their own;
- the default database file is inside the app's `instance_path`;
- `testing` ignores `DATABASE_URL` and `SECRET_KEY`;
- `overrides` change one app only and never the config classes;
- importing `config.py` reads nothing from the environment (a fresh copy of the module is loaded
  while `SECRET_KEY` and `DATABASE_URL` are set, and its classes stay empty of them);
- two `testing` apps have separate databases (a row added in one is not in the other);
- SQLite foreign keys are on for the app's engine but not for an engine created outside the factory;
- `db` is not bound to any app outside an app context.

Against the code on `main` before this change, 11 of the 13 fail. The full suite passes.

### 2.4 Trade-offs
**Pros**
- **Test isolation.** Every test can build its own app with its own database and settings, and the
  test config can never reach a real database through a stray `DATABASE_URL`.
- **No hidden order dependence.** Settings no longer depend on whether `config.py` was imported
  before or after the environment was set (for example by `python-dotenv` or a script).
- **Several apps per process.** Scripts, tests and the CLI each build independent apps; the SQLite
  listener no longer touches engines the app does not own.
- **One place for configuration.** The precedence (class → environment → overrides) is explicit in
  `create_app()` and documented.

**Cons**
- **Slightly more indirection.** A setting from the environment is found in `from_environment()`, not
  as a plain class attribute.
- **Extensions are still module-level objects.** `db`, `migrate` and `csrf` are created once in
  `extensions.py`, as Flask recommends, so models can import `db`. They hold no app until
  `init_app(app)`, and per-app state lives in `app.extensions`, but code that runs outside an app
  context cannot use them (a test checks this).
- **`overrides` is a plain mapping.** A misspelled key is accepted silently, like any Flask config key.
