"""ModerationService rules for the report queue (FR-19, UC-17; Design Figure 10)."""
from datetime import timedelta

import pytest

from app.models import ModerationAction, Prompt, Report, Review
from app.models.enums import (AccountStatus, ActionType, PromptStatus, ReportReason, ReportStatus, ReviewStatus,
                              Role)
from app.services.errors import ValidationError
from app.services.moderation_service import ModerationService
from app.utils import utcnow


@pytest.fixture
def people(db, make_user):
    admin = make_user("admin")
    admin.role = Role.ADMINISTRATOR
    author = make_user("author")
    reporter = make_user("reporter")
    other_reporter = make_user("reporter2")
    db.session.commit()
    return admin, author, reporter, other_reporter


def _prompt(db, owner, title="Free followers generator", status=PromptStatus.PUBLISHED):
    prompt = Prompt(owner_id=owner.id, title=title, status=status)
    db.session.add(prompt)
    db.session.commit()
    return prompt


def _report(db, reporter, prompt=None, review=None, reason=ReportReason.SPAM, created_at=None):
    report = Report(reporter_id=reporter.id, target_prompt_id=prompt.id if prompt else None,
                    target_review_id=review.id if review else None, reason=reason,
                    created_at=created_at or utcnow())
    db.session.add(report)
    db.session.commit()
    return report


def _errors(*args):
    with pytest.raises(ValidationError) as error:
        ModerationService.resolve(*args)
    return error.value.errors


def test_list_pending_is_oldest_first_and_skips_resolved_reports(db, people):
    _, author, reporter, other = people
    prompt = _prompt(db, author)
    now = utcnow()
    newer = _report(db, reporter, prompt, created_at=now)
    older = _report(db, other, prompt, created_at=now - timedelta(hours=1))
    resolved = _report(db, people[0], _prompt(db, author, "Another prompt"))
    resolved.status = ReportStatus.RESOLVED
    db.session.commit()

    assert [r.id for r in ModerationService.list_pending()] == [older.id, newer.id]


def test_dismiss_resolves_the_report_and_records_the_action(db, people):
    admin, author, reporter, _ = people
    prompt = _prompt(db, author)
    report = _report(db, reporter, prompt)

    action = ModerationService.resolve(report.id, admin, ActionType.DISMISS, "  Not spam  ")

    assert (action.admin_id, action.action_type, action.note) == (admin.id, ActionType.DISMISS, "Not spam")
    assert action.executed_at is not None
    assert (report.status, report.moderation_action_id) == (ReportStatus.RESOLVED, action.id)
    assert prompt.status == PromptStatus.PUBLISHED


def test_hide_hides_the_prompt_and_resolves_every_pending_report_about_it(db, people):
    admin, author, reporter, other = people
    prompt = _prompt(db, author)
    other_prompt = _prompt(db, author, "Unrelated prompt")
    first = _report(db, reporter, prompt)
    second = _report(db, other, prompt, reason=ReportReason.OTHER)
    unrelated = _report(db, reporter, other_prompt)

    action = ModerationService.resolve(first.id, admin, ActionType.HIDE, "")

    assert prompt.status == PromptStatus.HIDDEN
    assert action.note is None
    assert {r.id for r in action.reports} == {first.id, second.id}
    assert second.status == ReportStatus.RESOLVED
    assert unrelated.status == ReportStatus.PENDING
    assert other_prompt.status == PromptStatus.PUBLISHED


def test_hide_hides_a_reported_review(db, people):
    admin, author, reporter, _ = people
    prompt = _prompt(db, author)
    review = Review(user_id=reporter.id, prompt_id=prompt.id, comment="Spam link inside this review")
    db.session.add(review)
    db.session.commit()
    report = _report(db, author, review=review)

    ModerationService.resolve(report.id, admin, ActionType.HIDE, None)

    assert review.status == ReviewStatus.HIDDEN
    assert prompt.status == PromptStatus.PUBLISHED


def test_suspend_needs_a_note_and_changes_nothing_without_it(db, people):
    admin, author, reporter, _ = people
    prompt = _prompt(db, author)
    report = _report(db, reporter, prompt)

    assert _errors(report.id, admin, ActionType.SUSPEND, "   ") == {"note": "Add a note to suspend a user."}
    assert author.status == AccountStatus.ACTIVE
    assert report.status == ReportStatus.PENDING
    assert ModerationAction.query.count() == 0


def test_suspend_blocks_the_owner_and_hides_all_their_published_prompts(db, people):
    admin, author, reporter, _ = people
    reported = _prompt(db, author)
    other_published = _prompt(db, author, "Second published prompt")
    draft = _prompt(db, author, "A private draft", status=PromptStatus.DRAFT)
    archived = _prompt(db, author, "An archived prompt", status=PromptStatus.ARCHIVED)
    someone_else = _prompt(db, reporter, "Reporter's own prompt")
    report = _report(db, reporter, reported)

    action = ModerationService.resolve(report.id, admin, ActionType.SUSPEND, "Repeated spam")

    assert action.note == "Repeated spam"
    assert author.status == AccountStatus.SUSPENDED
    assert reported.status == other_published.status == PromptStatus.HIDDEN
    assert (draft.status, archived.status) == (PromptStatus.DRAFT, PromptStatus.ARCHIVED)
    assert someone_else.status == PromptStatus.PUBLISHED
    assert report.status == ReportStatus.RESOLVED


def test_suspend_on_a_review_report_blocks_the_review_author(db, people):
    admin, author, reporter, _ = people
    prompt = _prompt(db, author)
    reviewers_prompt = _prompt(db, reporter, "Reviewer's prompt")
    review = Review(user_id=reporter.id, prompt_id=prompt.id, comment="Abusive review text here")
    db.session.add(review)
    db.session.commit()
    report = _report(db, author, review=review)

    ModerationService.resolve(report.id, admin, ActionType.SUSPEND, "Abuse")

    assert reporter.status == AccountStatus.SUSPENDED
    assert reviewers_prompt.status == PromptStatus.HIDDEN
    assert author.status == AccountStatus.ACTIVE


def test_an_administrator_cannot_suspend_their_own_account(db, people):
    admin, _, reporter, _ = people
    report = _report(db, reporter, _prompt(db, admin, "Admin's prompt"))

    assert _errors(report.id, admin, ActionType.SUSPEND, "Self") == {
        "action": "Administrators cannot be suspended."}
    assert admin.status == AccountStatus.ACTIVE


def test_an_administrator_cannot_suspend_another_administrator(db, people, make_user):
    admin, _, reporter, _ = people
    other_admin = make_user("admin2")
    other_admin.role = Role.ADMINISTRATOR
    prompt = _prompt(db, other_admin, "Second admin's prompt")
    report = _report(db, reporter, prompt)

    assert _errors(report.id, admin, ActionType.SUSPEND, "Abuse") == {
        "action": "Administrators cannot be suspended."}
    assert other_admin.status == AccountStatus.ACTIVE
    assert prompt.status == PromptStatus.PUBLISHED
    assert report.status == ReportStatus.PENDING

    ModerationService.resolve(report.id, admin, ActionType.HIDE, None)  # hiding their content still works
    assert prompt.status == PromptStatus.HIDDEN


@pytest.mark.parametrize("action, note, expected", [
    ("Delete", None, {"action": "Choose Dismiss, Hide content or Suspend user."}),
    (ActionType.DISMISS, "x" * 501, {"note": "Keep the note to 500 characters or fewer."}),
])
def test_invalid_action_or_note_is_refused(db, people, action, note, expected):
    admin, author, reporter, _ = people
    report = _report(db, reporter, _prompt(db, author))

    assert _errors(report.id, admin, action, note) == expected
    assert report.status == ReportStatus.PENDING


def test_a_resolved_report_cannot_be_resolved_again(db, people):
    admin, author, reporter, _ = people
    report = _report(db, reporter, _prompt(db, author))
    ModerationService.resolve(report.id, admin, ActionType.DISMISS, None)

    assert _errors(report.id, admin, ActionType.HIDE, None) == {"report": "This report was already resolved."}


def test_unknown_report_returns_none(db, people):
    assert ModerationService.resolve(999, people[0], ActionType.DISMISS, None) is None
