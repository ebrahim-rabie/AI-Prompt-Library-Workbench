# Bonus Deliverables Draft — Ebrahim Mohamed (`202401474`)

**Branches:**
- `bonus/design-patterns` — Item 1D: Strategy & Adapter Design Patterns
- `bonus/req-evolution-ebrahim` — Item 2: FR-22 (Workbench Saved Presets) & FR-23 (Trending & Recommended Prompts)

---

## 1. Design Patterns & Trade-offs (For Bonus Report — Item 1D)

### 1.1 Strategy Pattern (`src/app/patterns/strategies/`)
Applied in three domain areas where behavior varies independently of the calling service:
1. **Search Sorting (`PromptSortStrategy` + `SortStrategyRegistry`):** `NewestSortStrategy`, `HighestRatedSortStrategy`, and `MostForkedSortStrategy` encapsulate SQLAlchemy `ORDER BY` clauses. `SearchService.search_published()` delegates ordering to `SortStrategyRegistry`.
2. **Workbench Export Formatting (`ExportFormatStrategy` + `ExportStrategyRegistry`):** `PlainTextExportStrategy` (`.txt`), `MarkdownExportStrategy` (`.md`), and `JsonExportStrategy` (`.json`) encapsulate MIME types, file extensions, and UTF-8 serialization. `WorkbenchService.export()` delegates to `ExportStrategyRegistry`.
3. **Discovery Ranking (`DiscoveryRankingStrategy` + `DiscoveryRankingRegistry`):** `TrendingRankingStrategy` (recency-weighted engagement decay) and `RecommendedRankingStrategy` (user tag/model affinity with Trending fallback) power `DiscoveryService.discover()` for FR-23.

**Trade-offs:**
- **Pros:** Enforces the Open/Closed Principle (new sort orders, export formats, or ranking algorithms register cleanly without modifying `SearchService`, `WorkbenchService`, or `DiscoveryService`); isolates each algorithm for focused unit testing; eliminates fragile `if/elif` chains.
- **Cons:** Introduces extra small classes and registry indirection, which slightly increases navigation depth for very simple single-line strategies (such as `.txt` vs `.md` serialization).

### 1.2 Adapter Pattern (`src/app/patterns/adapters/filename_adapter.py`)
- **Target Interface:** `FilenameSanitizer.build_export_filename(title, version_number, extension, fallback_id) -> str`
- **Adaptee (Third-Party Library):** `werkzeug.utils.secure_filename(filename) -> str`
- **Adapter:** `WerkzeugFilenameAdapter` wraps `werkzeug.utils.secure_filename`, caps stem length, handles empty outputs (such as symbol-only or non-ASCII titles) by falling back to `prompt-<id>`, and assembles versioned filenames cleanly.

**Trade-offs:**
- **Pros:** Decouples `WorkbenchService` from direct Werkzeug utility imports; standardizes edge-case handling (empty results, over-long filenames) in one place; enables trivial stub injection in unit tests or swapping to another library (e.g., `python-slugify`) without touching service logic.
- **Cons:** Adds an abstraction layer over a lightweight library function; justified because filename safety and fallback formatting are domain rules rather than raw library calls.

---

## 2. SRS v2 Additions (FR-22 & FR-23)

### Functional Requirements
- **FR-22 Save and Load Workbench Presets.** The system shall let a signed-in user save named sets of Workbench variable values (preset name 1 to 60 characters, unique per user and prompt, up to 10 presets per prompt) for any published prompt, reload a saved preset into the Workbench inputs, and delete their own presets. Guests may continue using the Workbench without saving presets. Scenario: a registered user saves a "Technical Blog" preset with filled variables, returns the next day, loads the preset into the Workbench, and generates a preview.
- **FR-23 Trending and Recommended Prompts.** The system shall provide a Discover page with a Trending feed (ranking published prompts from active authors by recency-weighted forks and ratings) and a Recommended feed (ranking published prompts not owned by or already saved by the signed-in user according to overlapping tags and target models from the user's collections, forks, and 4+ star ratings). Guests and users without history receive the Trending feed as a fallback. Scenario: a signed-in user who saved and rated Claude/Coding prompts opens Discover → Recommended for you and sees matching uncollected Claude/Coding prompts ranked first.

### IEEE Use Case Descriptions

#### UC-18 Manage Workbench Presets
- **Actor(s):** Registered User | **Priority / FR:** Medium; frequent; FR-22
- **Description:** The user saves, loads, and deletes named variable value sets inside the Workbench.
- **Pre-conditions:** The user is signed in and viewing a Published prompt's details page (UC-06).
- **Post-conditions:** The preset is stored in `workbench_presets`, loaded into the Workbench form, or removed.
- **Main flow:**
  1. The user fills one or more Workbench inputs, types a preset name, and selects **Save preset**.
  2. The system validates the name (1–60 chars, unique for this user and prompt, max 10 presets) and stores the variable values in `workbench_presets`.
  3. Later, the user selects a saved preset from the dropdown and clicks **Load**; the system fills the matching Workbench inputs and clears any stale preview.
- **Alternative flows:**
  - 1a. Guest visitor: preset controls are hidden and API requests return HTTP 401.
  - 2a. Empty, duplicate, or over-limit name: a validation message is shown and nothing is saved.
  - A1. Delete preset: the user selects a saved preset and clicks **Delete**; the system verifies ownership (HTTP 403 for other users) and removes the preset.
- **Relations:** Extends UC-12 (Use Workbench).

#### UC-19 Discover Trending & Recommended Prompts
- **Actor(s):** Guest, Registered User | **Priority / FR:** Medium; frequent; FR-23
- **Description:** A visitor browses trending published prompts or personalized prompt recommendations.
- **Pre-conditions:** None.
- **Post-conditions:** A ranked list of published prompts from active authors is displayed with links to prompt details.
- **Main flow:**
  1. The user opens **Discover** (`/discover`).
  2. The system applies `TrendingRankingStrategy` to published prompts from active authors and renders prompt cards.
  3. The user switches to **Recommended for you** (`?tab=recommended`); if signed in with saved collections, forks, or 4+ star ratings, the system applies `RecommendedRankingStrategy` and displays personalized results.
- **Alternative flows:**
  - 3a. Guest or signed-in user with no activity history: the system falls back to `TrendingRankingStrategy` and displays an informative hint.
- **Relations:** None (Discovery & Social diagram).

---

## 3. Design v2 Notes (For Class & Sequence Diagrams)

- **New Database Table (`workbench_presets`, Alembic revision `c9e2a4b7d103`):**
  - `id` (PK), `user_id` (FK → `users.id`, indexed), `prompt_id` (FK → `prompts.id`, indexed), `name` (VARCHAR 60), `values_json` (TEXT), `created_at` (DATETIME), `updated_at` (DATETIME), `UNIQUE(user_id, prompt_id, name)`.
- **New / Updated Classes:**
  - Model: `WorkbenchPreset`
  - Services: `WorkbenchPresetService`, `DiscoveryService`
  - Controllers: `workbench_preset_bp` (`workbench_preset_controller.py`), `discovery_bp` (`discovery_controller.py`)
  - Patterns: `PromptSortStrategy`, `SortStrategyRegistry`, `ExportFormatStrategy`, `ExportStrategyRegistry`, `DiscoveryRankingStrategy`, `DiscoveryRankingRegistry`, `FilenameSanitizer`, `WerkzeugFilenameAdapter`.
