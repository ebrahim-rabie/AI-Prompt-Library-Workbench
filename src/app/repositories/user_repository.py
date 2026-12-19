"""Account lookup and concurrent account updates."""

from sqlalchemy import func, or_

from ..extensions import db
from ..models import User
from .base_repository import BaseRepository


class UserRepository(BaseRepository):
    model = User

    @staticmethod
    def find_by_username_or_email(identifier):
        value = (identifier or "").strip().lower()
        if not value:
            return None
        return UserRepository.match_account(value, value)

    @staticmethod
    def match_account(username, email):
        return db.session.scalar(db.select(User).where(
            or_(func.lower(User.username) == username.lower(), func.lower(User.email) == email.lower())
        ))

    @staticmethod
    def username_taken(username):
        return db.session.scalar(db.select(User.id).where(func.lower(User.username) == username.lower())) is not None

    @staticmethod
    def email_taken(email):
        return db.session.scalar(db.select(User.id).where(func.lower(User.email) == email.lower())) is not None

    @staticmethod
    def increment_failed_attempts(user):
        # Increment in SQL so two simultaneous requests cannot overwrite each other.
        user.failed_login_attempts = User.failed_login_attempts + 1
        db.session.flush()
        db.session.refresh(user, ["failed_login_attempts"])
        return user.failed_login_attempts

    @staticmethod
    def lock_for_collection_creation(user_id):
        # Serialize the collection count and insert even on SQLite.
        db.session.execute(
            db.update(User).where(User.id == user_id).values(registered_at=User.registered_at)
            .execution_options(synchronize_session=False)
        )

    @staticmethod
    def by_username(username):
        return db.session.scalar(db.select(User).where(func.lower(User.username) == username.lower()))
