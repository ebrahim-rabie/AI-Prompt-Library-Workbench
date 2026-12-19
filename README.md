# AI Prompt Library & Workbench

Course: CSAI 203 - Introduction to Software Engineering (Fall 2026)  
Institution: Zewail City of Science, Technology and Innovation

## Team Members

- Mohamed Tamer - 202402014 (Representative: s-mohmed.refaay@zewailcity.edu.eg)
- Hassan Saad - 202402360
- Mazen Mohamed - 202400910
- Ebrahim Mohamed - 202401474

## Project Description

AI Prompt Library & Workbench is a community platform for creating, sharing, and testing reusable AI prompt templates. Registered users can define template variables, manage drafts, publish versioned prompts, fork existing templates, and organize collections. The platform includes an interactive workbench to test templates with custom variable inputs, as well as rating, review, and moderation features.

## Repository Structure

- `docs/` - Contains submitted documents and deliverables.
- `src/` - Application source code, organized following the MVC pattern.
- `tests/` - Test cases, unit tests, and validation scripts.
- `deployment/` - Deployment instructions, configuration files, and environment setup scripts.
- `migrations/` - Database migration scripts and schema files.

## Documents

- [Software Requirements Specification (SRS)](docs/CSAI203_SRS_202402014.pdf)
- [System Design Document](docs/CSAI203_Design_202402014.pdf)

## Setup and Running Instructions

1. Clone the repository:
   ```bash
   git clone https://github.com/ebrahim-rabie/AI-Prompt-Library-Workbench.git
   cd AI-Prompt-Library-Workbench
   ```

Requirements: Python 3.11 or newer. All commands run from the repository root.

2. Create a virtual environment and install dependencies:
   ```bash
   python -m venv .venv
   # Windows
   .venv\Scripts\activate
   # macOS / Linux
   source .venv/bin/activate

   pip install -r requirements-dev.txt   # the app plus pytest; requirements.txt alone is enough to run it
   ```

3. Environment configuration:
   Copy [`deployment/.env.example`](deployment/.env.example) to `.env` in the project root and fill in
   `SECRET_KEY` and `ADMIN_PASSWORD`. Leave `DATABASE_URL` empty to use SQLite (`instance/dev.db`).

4. Create the database (runs the scripts in `migrations/`):
   ```bash
   flask --app src/wsgi.py db upgrade
   ```

5. Load the first administrator and the initial tags:
   ```bash
   python deployment/seed.py
   ```

6. Run the application, then open http://127.0.0.1:5000:
   ```bash
   flask --app src/wsgi.py run
   ```

7. Run the tests:
   ```bash
   python -m pytest
   ```

## Running with Docker

Build the container image from the repository root:

```bash
docker build -t prompt-library-workbench .
```

The image runs the `production` configuration unless `FLASK_CONFIG` says otherwise, so it refuses to start
without a `SECRET_KEY`. To try it locally over plain HTTP, run it in development mode (migrations and
initial tag seeding run automatically on startup):

```bash
docker run --rm -p 5000:5000 \
  -e FLASK_CONFIG=development \
  -e SECRET_KEY="replace-with-a-random-secret-key" \
  -e ADMIN_USERNAME=admin \
  -e ADMIN_EMAIL=admin@example.com \
  -e ADMIN_PASSWORD="ChangeMe123!" \
  -v promptlib_data:/app/instance \
  prompt-library-workbench
```

Then open http://127.0.0.1:5000.

For production behind an HTTPS reverse proxy, leave `FLASK_CONFIG` unset (or set it to `production`), provide a random 32+ character `SECRET_KEY` (`python -c "import secrets; print(secrets.token_hex(32))"`), and pass your `DATABASE_URL`.

When a model changes, create a new migration with
`flask --app src/wsgi.py db migrate -m "describe the change"` and review the generated file before
committing it. Production settings are described in [deployment/README.md](deployment/README.md).

## Code Layout (MVC)

| Layer | Folder | Contents |
|---|---|---|
| Model | `src/app/models/` | SQLAlchemy entities for all 10 tables, enumerations, validation rules |
| Model | `src/app/services/` | Business rules called by the controllers (`AuthService`, `CollectionService`, ...) - names follow Design Figure 3 |
| Controller | `src/app/controllers/<domain>/` | Flask Blueprints grouped into five domain sub-packages (table below), plus `errors.py` for the error pages |
| Controller | `src/app/middleware/auth.py` | `AuthMiddleware`: `enforce_session_timeout`, `create_session`, `require_login` (401), `require_admin` (403), `check_ownership` (403), `not_owner` |
| View | `src/app/templates/<domain>/`, `src/app/static/` | Jinja2 templates in one folder per domain (all extend `base.html`; shared pieces in `partials/` and `errors/`) and CSS |

### Domain Blueprint packages

| Package | Blueprints | Requirements |
|---|---|---|
| `auth` | `auth`, `profile` | FR-01 to FR-03 |
| `prompts` | `prompts`, `versions`, `forks`, `workbench`, `workbench_presets` | FR-04 to FR-08, FR-12 to FR-14, FR-22 |
| `discovery` | `search`, `discovery`, `pages` (FAQ) | FR-09 to FR-11, FR-23 |
| `community` | `collections`, `feedback`, `reports` | FR-15 to FR-18 |
| `admin` | `tags`, `moderation` | FR-19, FR-20 |

Each package's `__init__.py` lists its Blueprints in `BLUEPRINTS`, and `create_app()` registers all
five packages through `register_blueprints()` in `src/app/controllers/__init__.py`. To add a feature,
put its controller in the matching domain package, add its Blueprint to that package's `BLUEPRINTS`,
put its templates in `templates/<domain>/`, and add tests under `tests/unit/` and `tests/integration/`.
A new domain also needs its name in `DOMAIN_PACKAGES`.
