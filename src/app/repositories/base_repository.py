"""Operations shared by the mapped entities."""

from ..extensions import db


class BaseRepository:
    """Subclasses specify their model. Writes join the current transaction."""

    @classmethod
    def get(cls, record_id):
        return db.session.get(cls.model, record_id)

    @staticmethod
    def add(record):
        db.session.add(record)

    @staticmethod
    def delete(record):
        db.session.delete(record)
