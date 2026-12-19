"""Notifications addressed to one user (FR-25)."""

from sqlalchemy.orm import joinedload

from ..extensions import db
from ..models import Notification, Prompt
from .base_repository import BaseRepository
from .pagination import paginate_query


class NotificationRepository(BaseRepository):
    model = Notification

    @staticmethod
    def page_for(recipient_id, page=1, per_page=20):
        """Newest first."""
        query = (
            Notification.query
            .options(joinedload(Notification.actor), joinedload(Notification.prompt).joinedload(Prompt.owner))
            .filter_by(recipient_id=recipient_id)
            .order_by(Notification.created_at.desc(), Notification.id.desc())
        )
        return paginate_query(query, page, per_page, default_per_page=per_page)

    @staticmethod
    def has_unread(recipient_id, actor_id, kind, prompt_id):
        """An unread notification about the same event from the same person already exists."""
        return db.session.query(
            Notification.query.filter_by(
                recipient_id=recipient_id, actor_id=actor_id, kind=kind, prompt_id=prompt_id, is_read=False
            ).exists()
        ).scalar()

    @staticmethod
    def unread_count(recipient_id):
        return Notification.query.filter_by(recipient_id=recipient_id, is_read=False).count()

    @staticmethod
    def mark_all_read(recipient_id):
        """Return how many notifications changed. Joins the current transaction."""
        return db.session.execute(
            db.update(Notification)
            .where(Notification.recipient_id == recipient_id, Notification.is_read.is_(False))
            .values(is_read=True)
        ).rowcount
