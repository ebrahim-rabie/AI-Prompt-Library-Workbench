"""Prompt ratings and reviews."""
import random
import time

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError, OperationalError

from ..extensions import db
from ..models import Prompt, Rating, Report, Review
from ..models.enums import PromptStatus, ReviewStatus
from ..utils import utcnow
from .errors import ForbiddenActionError, PromptNotAvailable, ValidationError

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


def _is_sqlite_lock_error(exc):
    return "locked" in str(exc).lower()


def _require_published_prompt(prompt_id, *, for_update=False):
    stmt = db.select(Prompt).where(Prompt.id == prompt_id)
    if for_update:
        stmt = stmt.with_for_update()
    prompt = db.session.scalar(stmt)
    if prompt is None or prompt.status != PromptStatus.PUBLISHED:
        raise PromptNotAvailable()
    if prompt.owner is not None and prompt.owner.is_suspended:
        raise PromptNotAvailable()
    return prompt


class FeedbackService:
    @staticmethod
    def get_review(review_id):
        return db.session.get(Review, review_id)

    @staticmethod
    def get_user_feedback(prompt_id, user):
        if user is None:
            return {"rating": None, "review": None}
        rating = db.session.scalar(
            db.select(Rating).where(Rating.prompt_id == prompt_id, Rating.user_id == user.id)
        )
        review = db.session.scalar(
            db.select(Review).where(Review.prompt_id == prompt_id, Review.user_id == user.id)
        )
        return {"rating": rating, "review": review}

    @staticmethod
    def recalc_average(prompt_id):
        avg = db.session.scalar(
            db.select(func.avg(Rating.value)).where(Rating.prompt_id == prompt_id)
        )
        rounded = round(float(avg), 1) if avg is not None else 0.0
        prompt = db.session.get(Prompt, prompt_id)
        if prompt is not None:
            prompt.average_rating = rounded
        return rounded

    @staticmethod
    def rate(user, prompt_id, raw_value):
        user_id = user.id
        for attempt in range(_MAX_LOCK_RETRIES):
            try:
                prompt = _require_published_prompt(prompt_id, for_update=True)
                if prompt.owner_id == user_id:
                    raise ForbiddenActionError(OWN_PROMPT_RATE_ERROR)

                value = _parse_rating_value(raw_value)

                rating = db.session.scalar(
                    db.select(Rating).where(Rating.user_id == user_id, Rating.prompt_id == prompt.id)
                )
                if rating is None:
                    rating = Rating(user_id=user_id, prompt_id=prompt.id, value=value)
                    db.session.add(rating)
                    created = True
                else:
                    rating.value = value
                    rating.updated_at = utcnow()
                    created = False

                db.session.flush()
                FeedbackService.recalc_average(prompt.id)
                db.session.commit()
                return rating, created
            except (PromptNotAvailable, ForbiddenActionError, ValidationError):
                db.session.rollback()
                raise
            except IntegrityError:
                db.session.rollback()
                if attempt == _MAX_LOCK_RETRIES - 1:
                    raise
            except OperationalError as exc:
                db.session.rollback()
                if _is_sqlite_lock_error(exc) and attempt < _MAX_LOCK_RETRIES - 1:
                    time.sleep(random.uniform(0.005, 0.03) * min(attempt + 1, 6))
                    continue
                raise

    @staticmethod
    def create_review(user, prompt_id, comment):
        prompt = _require_published_prompt(prompt_id)
        if prompt.owner_id == user.id:
            raise ForbiddenActionError(OWN_PROMPT_REVIEW_ERROR)

        cleaned = _validate_review_comment(comment)
        existing = db.session.scalar(
            db.select(Review).where(Review.user_id == user.id, Review.prompt_id == prompt.id)
        )
        if existing is not None:
            raise ValidationError({"comment": DUPLICATE_REVIEW_ERROR})

        review = Review(
            user_id=user.id,
            prompt_id=prompt.id,
            comment=cleaned,
            status=ReviewStatus.VISIBLE,
        )
        try:
            db.session.add(review)
            db.session.commit()
        except IntegrityError as exc:
            db.session.rollback()
            raise ValidationError({"comment": DUPLICATE_REVIEW_ERROR}) from exc
        except Exception:
            db.session.rollback()
            raise
        return review

    @staticmethod
    def edit_review(review_id, user, comment):
        review = db.session.get(Review, review_id)
        if review is None:
            return None
        if review.user_id != user.id:
            raise ForbiddenActionError(REVIEW_OWNER_ERROR)
        if review.status != ReviewStatus.VISIBLE:
            raise ValidationError({"comment": HIDDEN_REVIEW_EDIT_ERROR})

        _require_published_prompt(review.prompt_id)
        cleaned = _validate_review_comment(comment)
        try:
            review.comment = cleaned
            review.updated_at = utcnow()
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
        return review

    @staticmethod
    def delete_review(review_id, user):
        review = db.session.get(Review, review_id)
        if review is None:
            return None
        if review.user_id != user.id:
            raise ForbiddenActionError(REVIEW_OWNER_ERROR)

        prompt_id = review.prompt_id
        try:
            db.session.execute(
                db.delete(Report).where(Report.target_review_id == review.id)
            )
            db.session.delete(review)
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
        return prompt_id
