"""Prompt ratings and reviews."""
import random
import time

from ..models import Rating, Review
from ..models.enums import PromptStatus, ReviewStatus
from ..repositories.prompt_repository import PromptRepository
from ..repositories.rating_repository import RatingRepository
from ..repositories.report_repository import ReportRepository
from ..repositories.review_repository import ReviewRepository
from ..repositories.transaction import ConstraintViolation, PersistenceError, is_lock_error, transaction
from ..utils import utcnow
from .errors import ForbiddenActionError, PromptNotAvailable, ValidationError
from .notification_service import NotificationService

RATING_MIN = 1
RATING_MAX = 5
REVIEW_MIN = 10
REVIEW_MAX = 1000

RATING_VALUE_ERROR = f"Choose a rating between {RATING_MIN} and {RATING_MAX} stars."
REVIEW_LENGTH_ERROR = f"Write a review between {REVIEW_MIN} and {REVIEW_MAX:,} characters."
DUPLICATE_REVIEW_ERROR = "You have already reviewed this prompt. Edit your existing review instead."
HIDDEN_REVIEW_EDIT_ERROR = "This review was hidden by moderation and cannot be edited."
OWN_PROMPT_RATE_ERROR = "You cannot rate your own prompt."
OWN_PROMPT_REVIEW_ERROR = "You cannot review your own prompt."
REVIEW_OWNER_ERROR = "You can only change your own review."

_MAX_LOCK_RETRIES = 25


def _parse_rating_value(raw_value):
    if isinstance(raw_value, bool) or raw_value is None:
        raise ValidationError({"value": RATING_VALUE_ERROR})
    if isinstance(raw_value, str):
        raw_value = raw_value.strip()
        if not raw_value:
            raise ValidationError({"value": RATING_VALUE_ERROR})
    try:
        value = int(raw_value)
    except (TypeError, ValueError) as exc:
        raise ValidationError({"value": RATING_VALUE_ERROR}) from exc
    if value < RATING_MIN or value > RATING_MAX:
        raise ValidationError({"value": RATING_VALUE_ERROR})
    return value


def _validate_review_comment(raw_comment):
    comment = (raw_comment or "").strip()
    if len(comment) < REVIEW_MIN or len(comment) > REVIEW_MAX:
        raise ValidationError({"comment": REVIEW_LENGTH_ERROR})
    return comment


def _require_published_prompt(prompt_id, *, for_update=False):
    prompt = PromptRepository.find(prompt_id, for_update=for_update)
    if prompt is None or prompt.status != PromptStatus.PUBLISHED:
        raise PromptNotAvailable()
    if prompt.owner is not None and prompt.owner.is_suspended:
        raise PromptNotAvailable()
    return prompt


class FeedbackService:
    @staticmethod
    def get_review(review_id):
        return ReviewRepository.get(review_id)

    @staticmethod
    def get_user_feedback(prompt_id, user):
        if user is None:
            return {"rating": None, "review": None}
        rating = RatingRepository.for_user(prompt_id, user.id)
        review = ReviewRepository.for_user(prompt_id, user.id)
        return {"rating": rating, "review": review}

    @staticmethod
    def recalc_average(prompt_id):
        avg = RatingRepository.average(prompt_id)
        rounded = round(float(avg), 1) if avg is not None else 0.0
        prompt = PromptRepository.get(prompt_id)
        if prompt is not None:
            prompt.average_rating = rounded
        return rounded

    @staticmethod
    def rate(user, prompt_id, raw_value):
        user_id = user.id
        for attempt in range(_MAX_LOCK_RETRIES):
            try:
                with transaction():
                    prompt = _require_published_prompt(prompt_id, for_update=True)
                    if prompt.owner_id == user_id:
                        raise ForbiddenActionError(OWN_PROMPT_RATE_ERROR)

                    value = _parse_rating_value(raw_value)

                    rating = RatingRepository.for_user(prompt.id, user_id)
                    if rating is None:
                        rating = Rating(user_id=user_id, prompt_id=prompt.id, value=value)
                        RatingRepository.add(rating)
                        created = True
                        # Only a first rating notifies; changing it later does not repeat the notice.
                        NotificationService.on_rating(prompt, user, value)
                    else:
                        rating.value = value
                        rating.updated_at = utcnow()
                        created = False

                    FeedbackService.recalc_average(prompt.id)
                    return rating, created
            except ConstraintViolation:
                if attempt == _MAX_LOCK_RETRIES - 1:
                    raise
            except PersistenceError as exc:
                if is_lock_error(exc) and attempt < _MAX_LOCK_RETRIES - 1:
                    time.sleep(random.uniform(0.005, 0.03) * min(attempt + 1, 6))
                    continue
                raise

    @staticmethod
    def create_review(user, prompt_id, comment):
        prompt = _require_published_prompt(prompt_id)
        if prompt.owner_id == user.id:
            raise ForbiddenActionError(OWN_PROMPT_REVIEW_ERROR)

        cleaned = _validate_review_comment(comment)
        existing = ReviewRepository.for_user(prompt.id, user.id)
        if existing is not None:
            raise ValidationError({"comment": DUPLICATE_REVIEW_ERROR})

        review = Review(
            user_id=user.id,
            prompt_id=prompt.id,
            comment=cleaned,
            status=ReviewStatus.VISIBLE,
        )
        try:
            with transaction():
                ReviewRepository.add(review)
                NotificationService.on_review(prompt, user)
        except ConstraintViolation as exc:
            raise ValidationError({"comment": DUPLICATE_REVIEW_ERROR}) from exc
        return review

    @staticmethod
    def edit_review(review_id, user, comment):
        review = ReviewRepository.get(review_id)
        if review is None:
            return None
        if review.user_id != user.id:
            raise ForbiddenActionError(REVIEW_OWNER_ERROR)
        if review.status != ReviewStatus.VISIBLE:
            raise ValidationError({"comment": HIDDEN_REVIEW_EDIT_ERROR})

        _require_published_prompt(review.prompt_id)
        cleaned = _validate_review_comment(comment)
        with transaction():
            review.comment = cleaned
            review.updated_at = utcnow()
        return review

    @staticmethod
    def delete_review(review_id, user):
        review = ReviewRepository.get(review_id)
        if review is None:
            return None
        if review.user_id != user.id:
            raise ForbiddenActionError(REVIEW_OWNER_ERROR)

        prompt_id = review.prompt_id
        with transaction():
            ReportRepository.delete_for_review(review.id)
            ReviewRepository.delete(review)
        return prompt_id
