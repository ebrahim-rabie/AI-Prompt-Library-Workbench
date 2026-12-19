# Bonus Deliverables Draft — Mohamed Tamer (`202402014`)

**Branches:**
- `bonus/blueprints` — Item 1A: Project-Wide Modularization with Flask Blueprints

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
