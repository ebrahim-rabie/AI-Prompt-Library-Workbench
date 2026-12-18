# User Documentation — AI Prompt Library & Workbench

**Prepared by:** Ebrahim Mohamed (`202401474`)  
**Section:** User Documentation (Phase 5 Final Report — CSAI 203)

---

## 1. Overview & User Roles

**AI Prompt Library & Workbench** is a web application for discovering, authoring, testing, and sharing reusable AI prompt templates. Templates use `{{variable}}` placeholders so users can test different inputs locally in the built-in Workbench without contacting any external AI provider.

| Role | Capabilities |
|---|---|
| **Guest** | Browse, search, filter, and sort published prompts; view prompt details and reviews; test prompts in the Workbench, copy output, and export `.txt`, `.md`, or `.json`; read the FAQ; register or sign in. |
| **Registered User** | Everything a Guest can do, plus create/edit/delete drafts, define variables, publish prompts, manage versions and rollbacks, archive/restore prompts, fork other users' prompts, organize personal collections (including Favorites), rate and review prompts, report inappropriate content, and manage profile settings. |
| **Administrator** | Everything a Registered User can do, plus moderate pending user reports (Dismiss, Hide Content, Suspend User) and manage the platform tag catalog (Add, Rename, Delete unused tags). |

---

## 2. Getting Started

### 2.1 Creating an Account & Signing In
1. Click **Register** in the top navigation bar.
2. Enter a unique **username** (3–30 letters, digits, or underscores), a unique **email address**, a **display name**, and a **password** (at least 8 characters containing at least one letter and one digit).
3. Submit the form. Your account is created with a default **Favorites** collection and you are redirected to **Sign in**.
4. Sign in using either your username or email and your password.

> **Security notes:** Sessions expire automatically after **60 minutes** of inactivity. Five consecutive failed login attempts lock the account for **15 minutes**. Changing your password signs out all other active sessions.

### 2.2 Managing Your Profile
Open **Profile** from the top bar to update your display name or bio (up to 300 characters), or change your password by providing your current password and confirming the new one. Username and email are permanent identifiers and cannot be edited.

---

## 3. Finding Prompts (Search, Filter & Sort)

The home page (`/`) and `/search` display all **Published** prompts from active authors, 12 per page.

1. **Keyword Search:** Type a keyword into the top search bar and press **Search**. Matching is case-insensitive across prompt titles, descriptions, and tag names. Submitting an empty search lists all published prompts.
2. **Filter Panel:** Narrow results using any combination of:
   - **Target model:** `General`, `GPT`, `Claude`, `Gemini`, or `Other`.
   - **Minimum rating:** `3+ stars` or `4+ stars`.
   - **Tags:** Check one or more Domain/Task tags (selecting multiple tags narrows results to prompts carrying all selected tags).
3. **Sort Order:** Reorder results by **Newest** (default), **Highest rated**, or **Most forked**.
4. **Resetting Filters:** Click **Clear filters** in the filter bar (or in the empty-results message) to return to the full published list in one click.
5. **Pagination:** Use **Previous**, numbered pages, or **Next** at the bottom; your active keyword, filters, and sort order stay preserved across pages.

---

## 4. Viewing Details & Using the Workbench

Click any prompt card title to open its **Prompt Details** page (`/prompts/<id>`), showing the author, description, target model, tags, average rating and rating count, fork count, latest template text, variable list, visible reviews, and a link to the original prompt if it is a fork.

### 4.1 Testing a Prompt
The **Workbench** panel loads one labeled input per variable defined in the prompt's latest version, pre-filled with any default values:
- **Text:** single-line text input.
- **Long Text:** multi-line text area.
- **Number:** numeric input validated on both the browser and the server.
- **Required fields** are marked and must be non-empty before generating a preview.

Click **Generate preview** to substitute your values into every `{{placeholder}}`. The Workbench displays the generated prompt alongside its **character count** and **word count**. Nothing is sent to an AI model and none of your inputs are stored on the server.

### 4.2 Copying & Exporting Results
Once a valid preview is displayed:
- Click **Copy text** to copy the rendered prompt to your clipboard.
- Choose a format (**Plain text `.txt`**, **Markdown `.md`**, or **JSON `.json`**) and click **Download**.
  - `.txt` and `.md` contain the generated prompt text in UTF-8.
  - `.json` includes the prompt `title`, `version_number`, submitted `values`, and `generated_text`.

Editing any input clears the stale preview automatically so you never copy or download outdated text.

---

## 5. Authoring, Publishing, Versioning & Forking

### 5.1 Creating & Editing Drafts
1. Go to **My Prompts** → **New Prompt**.
2. Fill in the **title** (5–100 characters — the only field required to save a draft), optional **description** (up to 500 characters), **target model**, up to **5 tags**, and **template text** (up to 5,000 characters).
3. Insert placeholders using `{{name}}` (letters, digits, underscores; starting with a letter or underscore; up to 10 distinct variables). The editor detects variables automatically so you can configure each variable's label, type, default value, and required flag.
4. Click **Save Draft** to store your work privately under **My Prompts → Drafts**.

### 5.2 Publishing & Managing Lifecycle
- Click **Publish** on a draft once it has a valid title, non-empty description, target model, 1–5 tags, non-empty template text, and exact parity between placeholders and defined variables. If anything is missing, all issues are shown together and the prompt stays a draft.
- From **My Prompts**, manage prompts across three tabs:
  - **Drafts:** Edit, Publish, or Delete (with confirmation).
  - **Published:** Archive a prompt to remove it from public search while keeping existing forks and collections intact.
  - **Archived:** Restore an archived prompt back to Published status at any time.

### 5.3 Versions & Rollback
Editing a published prompt creates a new version (`v2`, `v3`, …) with an optional change note after passing the same publish checks. Authors can inspect the full version history and roll back to any earlier version — rollback copies the chosen version as the new latest version so history is never deleted.

### 5.4 Forking a Prompt
When viewing another user's published prompt while signed in:
1. Click **Fork prompt** on the details page.
2. The system creates a new **Draft** in your account containing a copy of the latest template text, variables, tags, and target model, linked back to the original prompt, and increments the original prompt's fork count.
3. You are taken directly to the draft editor to customize and optionally publish your fork. *(You cannot fork your own prompts.)*

---

## 6. Community Features & Administration

- **Collections:** Organize published prompts into up to 20 personal collections (plus the permanent **Favorites** collection) from any details page or your Collections view. Deleting a collection never deletes the prompts inside it.
- **Ratings & Reviews:** Signed-in users can rate other authors' published prompts (1–5 stars, updating the average immediately) and write, edit, or delete one text review (10–1,000 characters).
- **Reporting Content:** Signed-in users can report another user's prompt or review once per item by selecting a reason (`Spam`, `Inappropriate content`, `Copyright`, `Other`) and optional details. Reporters remain anonymous to the content owner.
- **Administration (`/admin/reports`, `/admin/tags`):** Administrators review pending reports oldest-first (`Dismiss`, `Hide Content`, or `Suspend User` with a required note) and add, rename, or delete unused Domain/Task tags.

---

## 7. Getting Help & Running Locally

- **In-App Help:** Visit `/faq` at any time for quick answers on variable syntax, drafts vs. published prompts, versioning, forking, Workbench privacy, moderation, and session timeouts.
- **Local & Docker Setup:** Full installation, database migration, seeding, and Docker commands are documented in the repository `README.md` and `deployment/README.md`.
