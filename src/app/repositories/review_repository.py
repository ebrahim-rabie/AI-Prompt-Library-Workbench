"""Prompt reviews and visibility queries."""

from ..extensions import db
from ..models import Review
from ..models.enums import ReviewStatus
from .base_repository import BaseRepository


class ReviewRepository(BaseRepository):
    model = Review

    @staticmethod
    def for_user(prompt_id, user_id):
        return db.session.scalar(
            db.select(Review).where(Review.prompt_id == prompt_id, Review.user_id == user_id)
        )

    @staticmethod
    def visible_for(prompt_id):
        return (
            Review.query.filter_by(prompt_id=prompt_id, status=ReviewStatus.VISIBLE)
            .order_by(Review.created_at.desc(), Review.id.desc())
            .all()
        )
