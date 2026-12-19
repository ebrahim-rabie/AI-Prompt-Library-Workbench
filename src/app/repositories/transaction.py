"""One commit per business operation using the current Flask application session."""

from contextlib import contextmanager

from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from ..extensions import db


class PersistenceError(Exception):
    """The database could not complete an operation."""


class ConstraintViolation(PersistenceError):
    """A write violated a database constraint."""


def rollback():
    db.session.rollback()


@contextmanager
def transaction():
    """Include any reads that already started the session's transaction."""
    try:
        yield
        db.session.commit()
    except IntegrityError as exc:
        rollback()
        raise ConstraintViolation() from exc
    except SQLAlchemyError as exc:
        rollback()
        raise PersistenceError() from exc
    except Exception:
        rollback()
        raise
