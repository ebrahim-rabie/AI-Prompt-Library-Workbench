"""Per-user ratings and aggregate scores."""

from sqlalchemy import func

from ..extensions import db
from ..models import Rating
from .base_repository import BaseRepository


class RatingRepository(BaseRepository):
    model = Rating

    @staticmethod
    def for_user(prompt_id, user_id):
        return db.session.scalar(
            db.select(Rating).where(Rating.prompt_id == prompt_id, Rating.user_id == user_id)
        )

    @staticmethod
    def count_for(prompt):
        return prompt.ratings.count()

    @staticmethod
    def counts_for(prompt_ids):
        if not prompt_ids:
            return {}
        rows = db.session.execute(
            db.select(Rating.prompt_id, func.count(Rating.id))
            .where(Rating.prompt_id.in_(prompt_ids))
            .group_by(Rating.prompt_id)
        ).all()
        return {prompt_id: count for prompt_id, count in rows}

    @staticmethod
    def average(prompt_id):
        # Include the current user's pending change in the aggregate.
        db.session.flush()
        return db.session.scalar(
            db.select(func.avg(Rating.value)).where(Rating.prompt_id == prompt_id)
        )

    @staticmethod
    def prompt_ids_at_least(user_id, minimum):
        return set(db.session.scalars(
            db.select(Rating.prompt_id).where(Rating.user_id == user_id, Rating.value >= minimum)
        ))
