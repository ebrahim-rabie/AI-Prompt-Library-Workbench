"""Follow entity (table: follows) - user-to-user author follow subscriptions."""

from sqlalchemy import CheckConstraint, UniqueConstraint

from ..extensions import db
from ..utils import utcnow


class Follow(db.Model):
    __tablename__ = "follows"

    id = db.Column(db.Integer, primary_key=True)
    follower_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    author_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    __table_args__ = (
        UniqueConstraint("follower_id", "author_id", name="uq_follows_follower_author"),
        CheckConstraint("follower_id != author_id", name="ck_follows_no_self_follow"),
    )

    follower = db.relationship(
        "User",
        foreign_keys=[follower_id],
        backref=db.backref("following_links", lazy="dynamic", cascade="all, delete-orphan"),
    )
    author = db.relationship(
        "User",
        foreign_keys=[author_id],
        backref=db.backref("follower_links", lazy="dynamic", cascade="all, delete-orphan"),
    )

    def __repr__(self):
        return f"<Follow {self.id} follower={self.follower_id} author={self.author_id}>"
