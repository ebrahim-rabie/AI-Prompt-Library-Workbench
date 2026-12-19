# Bonus Deliverables Draft — Mohamed Tamer (`202402014`): FR-25

**Branch:** `bonus/req-evolution-mohamed` — Item 2: Requirements Evolution (FR-25 In-app Notifications)

---

## 1. SRS v2 Additions (FR-25)

### Functional Requirement
- **FR-25 In-app Notifications.** The system shall notify a signed-in user inside the application when
  another user forks one of their prompts, rates it for the first time, reviews it, or starts following
  them, and when an administrator resolves a report the user submitted (FR-19). Each notification is
  saved in the same transaction as the action that caused it, so it exists only if that action was saved.
  The navigation bar shows the number of unread notifications. The **Notifications** page
  (`/notifications`) lists the user's notifications newest first, 20 per page, with unread ones
  highlighted; the user can open a notification (which marks it read and goes to the prompt or author it
  is about) or mark all notifications as read. Users never see another user's notifications, and a
  reporter is told only whether action was taken, not which user was suspended or which administrator
  decided. Notifications are shown only inside the application: email notifications stay out of
  scope, as SRS section 1.2 states.

### IEEE Use Case Description

#### UC-22 Receive and Read Notifications
- **Actor(s):** Registered User (recipient); other Registered Users and the Administrator cause notifications | **Priority / FR:** Medium; frequent; FR-25
- **Description:** A user learns what happened to their work and their reports without checking each prompt.
- **Pre-conditions:** The user is signed in.
- **Post-conditions:** The chosen notifications are marked read and the unread count is updated.
- **Main flow:**
  1. Another user forks (UC-13), rates or reviews (UC-15) the user's published prompt, or follows the user (UC-20); or an administrator resolves the user's report (UC-17).
  2. The service that performs the action calls `NotificationService` inside its transaction, which adds a `notifications` row for the recipient.
  3. On every page the navigation bar shows **Notifications** with the unread count.
  4. The user opens **Notifications**; the system lists their notifications newest first, unread ones highlighted.
  5. The user selects **Open** on a notification; the system marks it read and shows the prompt or the author's profile.
  6. The user selects **Mark all as read**; the system marks every unread notification of this user as read.
- **Alternative flows:**
  - 1a. The user changes an existing rating or follows an author they already follow, or repeats an action while its notification is still unread: no new notification is created.
  - 1b. The action is refused (invalid rating, review too short, forking one's own prompt): nothing is saved, so no notification is created.
  - 5a. The prompt is no longer published or its author is suspended: there is no **Open** link; the user selects **Mark as read** instead.
  - 5b. The notification belongs to another user: HTTP 403. It does not exist: HTTP 404. A visitor who is not signed in: HTTP 401.
  - 4a. The user has no notifications: an empty state explains what will appear and links to **My Prompts**.
- **Relations:** Included in the *Discovery & Social* use case diagram with UC-20 (FR-24); triggered by UC-13, UC-15, UC-17 and UC-20.

---

## 2. Design v2 Notes (For Class & Sequence Diagrams)

### Class diagram additions
- **`Notification`** entity (table `notifications`): `id`, `recipient_id` → User, `actor_id` → User (nullable), `prompt_id` → Prompt (nullable, `ON DELETE SET NULL`), `kind` (`Fork`, `Rating`, `Review`, `Follow`, `ReportResolved`, CHECK constraint), `message` (text snapshot, 300), `is_read`, `created_at`. Index on (`recipient_id`, `is_read`). User 1 — * Notification (as recipient).
- **`NotificationRepository`** (extends `BaseRepository`): `page_for()`, `unread_count()`, `mark_all_read()`.
- **`NotificationService`**: `on_fork()`, `on_rating()`, `on_review()`, `on_follow()`, `on_reports_resolved()`, `list_for()`, `unread_count()`, `mark_read()`, `mark_all_read()`.
- **`NotificationController`** (`notifications` Blueprint in the `community` package): `GET /notifications`, `POST /notifications/<id>/read`, `POST /notifications/read-all`, and a context processor for the nav badge.
- Dependencies: `ForkService`, `FeedbackService`, `FollowService` and `ModerationService` → `NotificationService`.

### Sequence (fork example)
`User → fork_controller.fork_prompt() → ForkService.fork_prompt() → transaction() { PromptRepository.increment_forks(); PromptRepository.add(fork); NotificationService.on_fork() → NotificationRepository.add() } → commit`. If any step fails, the transaction rolls back and neither the fork nor the notification is saved.

### Migration
`migrations/versions/3dfb0b5174c9_add_notifications_table.py` (revises `d4f1c8a92b01`, FR-24). `flask db check` reports no difference between the models and the migrations.

---

## 3. Implementation Decisions
- **Same transaction, no commit in the notifier.** The `on_*` methods only add a row; the calling service commits. A notification therefore never describes an action that was rolled back (a test makes the notification store fail and checks the fork is rolled back too).
- **Message snapshot.** The text is stored when the event happens, so renaming a prompt later does not rewrite history; the `prompt_id` link is used only to offer **Open** while the prompt is still public.
- **No repeated notices.** Only the first rating notifies; changing it does not. While a notification is unread, the same person doing the same thing again (unfollow and follow, or delete and re-post a review) adds no copy, so nobody can flood another user's list. Once it is read, a new event notifies again.
- **Privacy for reports.** The reporter is told "no rule was broken" (Dismiss) or "action was taken" (Hide or Suspend), without naming the administrator (`actor_id` is empty) or saying who was suspended.
- **Plain text.** Names and titles are escaped by Jinja; a test registers `<script>` as a display name.
- **Header.** The signed-in navigation now has one more link, so below 1240 px wide the search field moves to its own row for signed-in users (the layout used below 860 px), instead of being squeezed.

---

## 4. Tests (`tests/integration/test_notifications.py`, 12 tests)
1. Fork, first rating, review and follow each notify the author with the right text, actor and prompt; the person acting gets nothing.
2. Changing a rating or following again does not create a second notification.
3. Refused actions (invalid rating, short review, forking one's own prompt) create no notification.
4. The notification is saved in the same transaction as the fork: when it cannot be saved, the fork is rolled back.
5. Resolving a report (Dismiss and Hide, 2 tests) tells each reporter once, without naming the administrator.
6. The page lists newest first; the badge count and `aria-label` update; **Open** marks read and redirects; an outside `next` address is ignored; **Mark all as read** clears the badge.
7. Another user's notification returns 403, a missing one 404, and **Mark all as read** changes only the user's own.
8. Names are shown as plain text.
9. Empty state and pagination (20 per page).
10. Visitors see no Notifications link and get 401.
11. Unfollow + follow three times and delete + re-post a review add one notice each while unread; after **Mark all as read**, a new follow notifies again.

`tests/unit/test_notification_service.py` (7 tests) checks `NotificationService` on its own, without HTTP: the `on_*` methods never commit (a rollback removes the row), nobody is told about their own action, messages keep the names and title of the moment, a repeat is skipped only while the same notice is unread, each reporter is told once without naming the administrator, `mark_read` refuses another user's notice, and counts and pages belong to one user.

`tests/integration/test_nfr02_security.py` also lists the three new routes, so its checks cover them: 401 when signed out, 403 for another user or an administrator.
