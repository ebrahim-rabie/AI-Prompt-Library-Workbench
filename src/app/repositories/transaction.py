"""One commit per business operation using the current Flask application session."""

from contextlib import contextmanager

# Expose the same error types for reads and writes, including failures before a commit.
from sqlalchemy.exc import IntegrityError as ConstraintViolation
from sqlalchemy.exc import SQLAlchemyError as PersistenceError

from ..extensions import db


def rollback():
    db.session.rollback()


@contextmanager
def transaction():
    """Include any reads that already started the session's transaction."""
    try:
        yield
        db.session.commit()
    except Exception:
        rollback()
        raise
