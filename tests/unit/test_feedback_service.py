"""FeedbackService unit tests."""
import pytest

from app.models import Prompt, PromptVersion, Rating, Report, Review
from app.models.enums import AccountStatus, PromptStatus, ReportReason, ReviewStatus
from app.services.errors import ForbiddenActionError, PromptNotAvailable, ValidationError
from app.services.feedback_service import (
    DUPLICATE_REVIEW_ERROR,
    HIDDEN_REVIEW_EDIT_ERROR,
    RATING_VALUE_ERROR,
    REVIEW_LENGTH_ERROR,
    FeedbackService,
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


def test_rate_creates_and_updates_average_in_same_transaction(db, make_user):
    owner = make_user("alice")
    bob = make_user("bob")
    carol = make_user("carol")
    prompt = _published_prompt(db, owner)

    rating, created = FeedbackService.rate(bob, prompt.id, 3)
    assert created is True
    assert rating.value == 3
    assert rating.updated_at is None
    assert float(prompt.average_rating) == 3.0
    assert prompt.rating_count == 1

    updated, created = FeedbackService.rate(bob, prompt.id, "5")
    assert created is False
    assert updated.id == rating.id
    assert updated.value == 5
    assert updated.updated_at is not None
    assert float(prompt.average_rating) == 5.0
    assert prompt.rating_count == 1

    FeedbackService.rate(carol, prompt.id, 4)
    assert float(prompt.average_rating) == 4.5
    assert prompt.rating_count == 2


def test_rate_rounds_average_to_one_decimal(db, make_user):
    owner = make_user("alice")
    prompt = _published_prompt(db, owner)
    for idx, value in enumerate((5, 4, 4), start=1):
        user = make_user(f"rater{idx}")
        FeedbackService.rate(user, prompt.id, value)

    assert float(prompt.average_rating) == 4.3
    assert prompt.rating_count == 3


@pytest.mark.parametrize("bad_value", [0, 6, -1, "0", "6", "abc", "", None, True, False])
def test_rate_rejects_invalid_values(db, make_user, bad_value):
    owner = make_user("alice")
    bob = make_user("bob")
    prompt = _published_prompt(db, owner)

    with pytest.raises(ValidationError) as exc:
        FeedbackService.rate(bob, prompt.id, bad_value)
    assert exc.value.errors == {"value": RATING_VALUE_ERROR}
    assert Rating.query.count() == 0
    assert float(prompt.average_rating) == 0.0


def test_rate_blocks_owner(db, make_user):
    owner = make_user("alice")
    prompt = _published_prompt(db, owner)

    with pytest.raises(ForbiddenActionError):
        FeedbackService.rate(owner, prompt.id, 5)
    assert Rating.query.count() == 0


@pytest.mark.parametrize("status", [PromptStatus.DRAFT, PromptStatus.ARCHIVED, PromptStatus.HIDDEN])
def test_rate_rejects_non_published_prompt(db, make_user, status):
    owner = make_user("alice")
    bob = make_user("bob")
    prompt = _published_prompt(db, owner, status=status)

    with pytest.raises(PromptNotAvailable):
        FeedbackService.rate(bob, prompt.id, 4)


def test_rate_rejects_missing_or_suspended_owner_prompt(db, make_user):
    owner = make_user("alice")
    bob = make_user("bob")
    prompt = _published_prompt(db, owner)
    owner.status = AccountStatus.SUSPENDED
    db.session.commit()

    with pytest.raises(PromptNotAvailable):
        FeedbackService.rate(bob, prompt.id, 4)
    with pytest.raises(PromptNotAvailable):
        FeedbackService.rate(bob, 999999, 4)


def test_create_review_accepts_length_boundaries_and_trims(db, make_user):
    owner = make_user("alice")
    bob = make_user("bob")
    carol = make_user("carol")
    prompt = _published_prompt(db, owner)

    short_ok = FeedbackService.create_review(bob, prompt.id, "  0123456789  ")
    assert short_ok.comment == "0123456789"
    assert short_ok.status == ReviewStatus.VISIBLE

    long_ok = FeedbackService.create_review(carol, prompt.id, "x" * 1000)
    assert len(long_ok.comment) == 1000


@pytest.mark.parametrize("bad_comment", ["", "   ", "too short", "   123456789   ", "a" * 1001])
def test_create_review_rejects_invalid_length(db, make_user, bad_comment):
    owner = make_user("alice")
    bob = make_user("bob")
    prompt = _published_prompt(db, owner)

    with pytest.raises(ValidationError) as exc:
        FeedbackService.create_review(bob, prompt.id, bad_comment)
    assert exc.value.errors == {"comment": REVIEW_LENGTH_ERROR}
    assert Review.query.count() == 0


def test_create_review_blocks_owner_and_duplicates(db, make_user):
    owner = make_user("alice")
    bob = make_user("bob")
    prompt = _published_prompt(db, owner)

    with pytest.raises(ForbiddenActionError):
        FeedbackService.create_review(owner, prompt.id, "Self review should fail.")

    FeedbackService.create_review(bob, prompt.id, "Clear and accurate prompt template.")
    with pytest.raises(ValidationError) as exc:
        FeedbackService.create_review(bob, prompt.id, "Second review should be rejected.")
    assert exc.value.errors == {"comment": DUPLICATE_REVIEW_ERROR}


def test_edit_and_delete_review_enforce_ownership_and_cleanup_reports(db, make_user):
    owner = make_user("alice")
    bob = make_user("bob")
    carol = make_user("carol")
    prompt = _published_prompt(db, owner)

    review = FeedbackService.create_review(bob, prompt.id, "Initial helpful review text.")

    with pytest.raises(ForbiddenActionError):
        FeedbackService.edit_review(review.id, carol, "Trying to edit someone else's review.")

    edited = FeedbackService.edit_review(review.id, bob, "Updated review after version 2.")
    assert edited.comment == "Updated review after version 2."
    assert edited.updated_at is not None

    review.status = ReviewStatus.HIDDEN
    db.session.commit()
    with pytest.raises(ValidationError) as exc:
        FeedbackService.edit_review(review.id, bob, "Attempt to edit hidden review.")
    assert exc.value.errors == {"comment": HIDDEN_REVIEW_EDIT_ERROR}

    db.session.add(Report(reporter_id=carol.id, target_review_id=review.id, reason=ReportReason.SPAM))
    db.session.commit()

    with pytest.raises(ForbiddenActionError):
        FeedbackService.delete_review(review.id, carol)

    deleted_prompt_id = FeedbackService.delete_review(review.id, bob)
    assert deleted_prompt_id == prompt.id
    assert db.session.get(Review, review.id) is None
    assert Report.query.filter_by(target_review_id=review.id).count() == 0
