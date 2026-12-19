"""ReportService unit tests."""
import pytest

from app.models import Prompt, PromptVersion, Report, Review
from app.models.enums import AccountStatus, PromptStatus, ReportReason, ReportStatus, ReviewStatus
from app.services.errors import (
    AlreadyReportedError,
    ForbiddenActionError,
    PromptNotAvailable,
    ValidationError,
)
from app.services.report_service import (
    ALREADY_REPORTED_PROMPT_ERROR,
    ALREADY_REPORTED_REVIEW_ERROR,
    DETAILS_TOO_LONG_ERROR,
    REASON_ERROR,
    ReportService,
)


def _published_prompt(db, owner, *, status=PromptStatus.PUBLISHED, title="Summarize an article"):
    prompt = Prompt(
        owner=owner,
        status=status,
        title=title,
        description="A useful summary",
        target_model="GPT",
    )
    prompt.versions.append(PromptVersion(version_number=1, template_body="Summarize {{topic}}"))
    db.session.add(prompt)
    db.session.commit()
    return prompt


@pytest.mark.parametrize("reason", ReportReason.ALL)
def test_report_prompt_accepts_all_valid_reasons_and_optional_details(db, make_user, reason):
    owner = make_user("alice")
    reporter = make_user("bob")
    prompt = _published_prompt(db, owner)

    report = ReportService.report_prompt(reporter, prompt.id, reason, "  " + ("d" * 300) + "  ")
    assert report.status == ReportStatus.PENDING
    assert report.reason == reason
    assert report.details == "d" * 300
    assert report.target_prompt_id == prompt.id
    assert report.target_review_id is None
    assert report.reporter_id == reporter.id


def test_report_prompt_normalizes_blank_details_to_none(db, make_user):
    owner = make_user("alice")
    reporter = make_user("bob")
    prompt = _published_prompt(db, owner)

    report = ReportService.report_prompt(reporter, prompt.id, ReportReason.SPAM, "   ")
    assert report.details is None


def test_report_review_creates_pending_report(db, make_user):
    owner = make_user("alice")
    reviewer = make_user("bob")
    reporter = make_user("carol")
    prompt = _published_prompt(db, owner)
    review = Review(user_id=reviewer.id, prompt_id=prompt.id, comment="Review to be reported.")
    db.session.add(review)
    db.session.commit()

    report = ReportService.report_review(reporter, review.id, ReportReason.INAPPROPRIATE, "Abusive text")
    assert report.status == ReportStatus.PENDING
    assert report.target_review_id == review.id
    assert report.target_prompt_id is None
    assert report.reason == ReportReason.INAPPROPRIATE
    assert report.details == "Abusive text"


def test_duplicate_reports_by_same_user_are_refused(db, make_user):
    owner = make_user("alice")
    reviewer = make_user("bob")
    reporter = make_user("carol")
    other = make_user("dave")
    prompt = _published_prompt(db, owner)
    review = Review(user_id=reviewer.id, prompt_id=prompt.id, comment="Review text for report test.")
    db.session.add(review)
    db.session.commit()

    ReportService.report_prompt(reporter, prompt.id, ReportReason.SPAM)
    with pytest.raises(AlreadyReportedError) as exc:
        ReportService.report_prompt(reporter, prompt.id, ReportReason.OTHER)
    assert exc.value.message == ALREADY_REPORTED_PROMPT_ERROR

    ReportService.report_review(reporter, review.id, ReportReason.COPYRIGHT)
    ReportService.report_prompt(other, prompt.id, ReportReason.SPAM)

    with pytest.raises(AlreadyReportedError) as exc:
        ReportService.report_review(reporter, review.id, ReportReason.SPAM)
    assert exc.value.message == ALREADY_REPORTED_REVIEW_ERROR

    assert Report.query.count() == 3


def test_report_validates_reason_and_details_length(db, make_user):
    owner = make_user("alice")
    reporter = make_user("bob")
    prompt = _published_prompt(db, owner)

    with pytest.raises(ValidationError) as exc:
        ReportService.report_prompt(reporter, prompt.id, "Not a reason", "x" * 301)
    assert exc.value.errors == {
        "reason": REASON_ERROR,
        "details": DETAILS_TOO_LONG_ERROR,
    }
    assert Report.query.count() == 0


def test_report_blocks_own_prompt_and_own_review(db, make_user):
    owner = make_user("alice")
    reviewer = make_user("bob")
    prompt = _published_prompt(db, owner)
    review = Review(user_id=reviewer.id, prompt_id=prompt.id, comment="Bob's own review text.")
    db.session.add(review)
    db.session.commit()

    with pytest.raises(ForbiddenActionError):
        ReportService.report_prompt(owner, prompt.id, ReportReason.SPAM)
    with pytest.raises(ForbiddenActionError):
        ReportService.report_review(reviewer, review.id, ReportReason.SPAM)


def test_report_rejects_unavailable_targets_and_bad_call(db, make_user):
    owner = make_user("alice")
    reviewer = make_user("bob")
    reporter = make_user("carol")
    draft = _published_prompt(db, owner, status=PromptStatus.DRAFT, title="Draft prompt")
    hidden = _published_prompt(db, owner, status=PromptStatus.HIDDEN, title="Hidden prompt")
    published = _published_prompt(db, owner, status=PromptStatus.PUBLISHED, title="Public prompt")
    hidden_review = Review(
        user_id=reviewer.id,
        prompt_id=published.id,
        comment="Already hidden review.",
        status=ReviewStatus.HIDDEN,
    )
    db.session.add(hidden_review)
    db.session.commit()

    for bad_id in (draft.id, hidden.id, 999999):
        with pytest.raises(PromptNotAvailable):
            ReportService.report_prompt(reporter, bad_id, ReportReason.SPAM)

    for bad_review_id in (hidden_review.id, 999999):
        with pytest.raises(PromptNotAvailable):
            ReportService.report_review(reporter, bad_review_id, ReportReason.SPAM)

    owner.status = AccountStatus.SUSPENDED
    db.session.commit()
    with pytest.raises(PromptNotAvailable):
        ReportService.report_prompt(reporter, published.id, ReportReason.SPAM)

    with pytest.raises(ValueError):
        ReportService.create_report(reporter, reason=ReportReason.SPAM)
    with pytest.raises(ValueError):
        ReportService.create_report(reporter, prompt_id=1, review_id=1, reason=ReportReason.SPAM)
