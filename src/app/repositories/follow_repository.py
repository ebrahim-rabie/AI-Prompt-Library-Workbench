"""Relationships between followers and active authors."""

from sqlalchemy import func

from ..models import Follow, User
from ..models.enums import AccountStatus
from .base_repository import BaseRepository


class FollowRepository(BaseRepository):
    model = Follow

    @staticmethod
    def find(follower_id, author_id):
        return Follow.query.filter_by(follower_id=follower_id, author_id=author_id).first()

    @staticmethod
    def follower_count(author_id):
        return (
            Follow.query
            .join(User, Follow.follower_id == User.id)
            .filter(Follow.author_id == author_id, User.status == AccountStatus.ACTIVE)
            .count()
        )

    @staticmethod
    def following_count(user_id):
        return (
            Follow.query
            .join(User, Follow.author_id == User.id)
            .filter(Follow.follower_id == user_id, User.status == AccountStatus.ACTIVE)
            .count()
        )

    @staticmethod
    def followed_authors(follower_id):
        return (
            User.query
            .join(Follow, Follow.author_id == User.id)
            .filter(Follow.follower_id == follower_id, User.status == AccountStatus.ACTIVE)
            .order_by(func.lower(User.display_name).asc(), User.id.asc())
            .all()
        )
