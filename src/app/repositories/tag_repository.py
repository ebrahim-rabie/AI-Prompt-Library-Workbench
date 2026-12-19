"""Tag queries for the editor and tag management."""

from ..extensions import db
from ..models import Tag
from .base_repository import BaseRepository


class TagRepository(BaseRepository):
    model = Tag

    @staticmethod
    def by_ids(ids):
        return db.session.scalars(db.select(Tag).where(Tag.id.in_(ids))).all()
