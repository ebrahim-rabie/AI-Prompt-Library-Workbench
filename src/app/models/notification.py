"""Notification entity (table: notifications) - in-app notices for a user (FR-25)."""
from sqlalchemy import CheckConstraint, Index

from ..extensions import db
from ..utils import utcnow
from .enums import NotificationKind, check_in


class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    recipient_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    # The prompt the notice is about. Kept as a link only: the text below is a snapshot.
    prompt_id = db.Column(db.Integer, db.ForeignKey("prompts.id", ondelete="SET NULL"), nullable=True)
    kind = db.Column(db.String(20), nullable=False)
    message = db.Column(db.String(300), nullable=False)
    is_read = db.Column(db.Boolean, nullable=False, default=False, server_default="0")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    __table_args__ = (
        CheckConstraint(check_in("kind", NotificationKind.ALL), name="kind_valid"),
        # The list page and the unread badge both filter by recipient.
        Index("ix_notifications_recipient_read", "recipient_id", "is_read"),
    )

    recipient = db.relationship(
        "User",
        foreign_keys=[recipient_id],
        backref=db.backref("notifications", lazy="dynamic", cascade="all, delete-orphan"),
    )
    actor = db.relationship("User", foreign_keys=[actor_id])
    prompt = db.relationship("Prompt")

    def __repr__(self):
        return f"<Notification {self.id} {self.kind} to={self.recipient_id} read={self.is_read}>"
