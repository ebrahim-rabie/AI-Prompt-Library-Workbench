# Bonus Deliverables Draft — Mazen Mohamed

**Branches:**
- `bonus/req-evolution-mazen` — Item 2: FR-24 (Follow Authors & Following Feed)
- `bonus/test-coverage` — Item 3: Flask `app.test_client()` Integration Suite & `pytest-cov` Coverage (≥ 80%)

---

## 1. SRS v2 Additions (FR-24)

### Functional Requirement
- **FR-24 Follow Authors and Following Feed.** The system shall allow signed-in users to follow and unfollow other active authors from an author's public profile page (`/users/<username>`) or a published prompt's details page, view an author's public profile with published prompts and follower counts, and open a dedicated **Following** feed (`/following`) listing published prompts from active followed authors ordered newest-first. Users cannot follow themselves, duplicate follow actions are idempotent, and suspended or missing authors are hidden from feeds and public profiles. Guests may view public author profiles with a sign-in prompt and receive HTTP 401 on protected follow/feed endpoints.

### IEEE Use Case Description

#### UC-20 Follow Authors & Browse Following Feed
- **Actor(s):** Guest (public profile view only), Registered User | **Priority / FR:** Medium; frequent; FR-24
- **Description:** A user views public author profiles, toggles follow subscriptions on authors, and browses a personalized feed of published prompts from followed authors.
- **Pre-conditions:** The target author account exists and is Active.
- **Post-conditions:** A row is added to or removed from `follows`, follower counts reflect active subscribers, and `/following` lists published prompts from followed active authors.
- **Main flow:**
  1. The user opens an author profile (`/users/<username>`) via a link on a prompt card or prompt details page.
  2. The system displays the author's display name, username, bio, follower/following counts, and paginated published prompts.
  3. A signed-in user selects **Follow** (`POST /authors/<author_id>/follow`); the system creates a `follows` record and updates follower state.
  4. The user opens **Following** (`/following`); `FollowService.get_following_feed()` queries published prompts authored by active users in the viewer's `follows` list and renders them newest-first alongside the list of followed authors.
  5. Selecting **Unfollow** (`POST /authors/<author_id>/unfollow`) removes the `follows` link and updates the feed.
- **Alternative flows:**
  - 1a. Missing or suspended author: the system returns HTTP 404 (*Author not found*).
  - 3a. Guest visitor clicks Follow or requests `/following`: the UI directs guests to Sign in, and protected endpoints return HTTP 401.
  - 3b. User targets their own account: self-follow/unfollow is blocked with HTTP 403 and enforced at the database level via `ck_follows_no_self_follow`.
  - 4a. User follows no authors or followed authors have no published prompts: an informative empty state with a link to **Discover** is shown.
- **Relations:** Included in the *Discovery & Social* Use Case Diagram alongside FR-23 and FR-25.

---

## 2. Design v2 Notes (For Class & Sequence Diagrams)

- **New Database Table (`follows`, Alembic revision `d4f1c8a92b01`):**
  - `id` (PK), `follower_id` (FK → `users.id`, indexed, NOT NULL), `author_id` (FK → `users.id`, indexed, NOT NULL), `created_at` (DATETIME, NOT NULL).
  - Constraints: `UNIQUE(follower_id, author_id)` (`uq_follows_follower_author`) and `CHECK(follower_id != author_id)` (`ck_follows_no_self_follow`).
- **New / Updated Classes:**
  - Model: `Follow` (`src/app/models/follow.py`)
  - Service: `FollowService` (`src/app/services/follow_service.py`) + `AuthorNotAvailable` error (`src/app/services/errors.py`)
  - Controller (`controllers/community/`): `follow_bp` (`src/app/controllers/community/follow_controller.py`) registered via `controllers/community/__init__.py`
  - Views: `templates/community/author_profile.html`, `templates/community/following.html`, `templates/community/_follow_author.html`, shared card `templates/partials/_prompt_card.html`
- **Trade-offs & Alignment:**
  - **Self-referential join entity (`Follow`) over plain association table:** Storing `Follow` as a first-class model with `id` and `created_at` makes unique/check constraints explicit, matches SQLAlchemy relationship cleanup (`delete-orphan`), and prepares cleanly for future repository wrapping (Item 1C) or follow-notification hooks (FR-25).
  - **Shared card partial and utility pagination:** Extracting `partials/_prompt_card.html` and `utils.paginate_query` keeps Search, Discover, Author Profile, and Following grids consistent without duplicating SQL clamping or markup.

---

## 3. Item 3: Test Client Integration Suite & Coverage (`bonus/test-coverage`)

### 3.1 CI & Dependencies
- Added `pytest-cov==7.1.0` to `requirements.txt`.
- Updated `.github/workflows/ci.yml` (`tests` job) to execute:
  ```bash
  python -m pytest --cov=src/app/controllers --cov=src/app/repositories --cov-report=term-missing --cov-fail-under=80
  ```

### 3.2 New End-to-End `app.test_client()` & Repository Tests
- Added `tests/integration/test_controller_repository_coverage.py` exercising full multi-step HTTP journeys (`auth` → `prompts` authoring/publishing → `collections` → `follows` → `feedback` → `workbench` / `workbench_presets` JSON & exports → `forks`) plus controller/repository boundary error and pagination paths (`400`, `404`, `pagination.py` clamping, `is_lock_error`).

### 3.3 Measured Coverage Summary
- **Command:** `python -m pytest --cov=src/app/controllers --cov=src/app/repositories --cov-report=term-missing --cov-fail-under=80`
- **Result:** **443 passed**, **97.08% total coverage** across `controllers/` and `repositories/` (`1,196 / 1,232` statements; minimum required: `80%`).
- Every individual controller module reached **81%–100%** (including `workbench_preset_controller.py`: `100%`, `workbench_controller.py`: `100%`, `follow_controller.py`: `100%`) and every repository module reached **96%–100%** (including `pagination.py`: `100%`, `prompt_repository.py`: `100%`, `transaction.py`: `100%`).
