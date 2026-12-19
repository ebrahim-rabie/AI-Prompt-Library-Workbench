"""Tag queries for the editor and tag management."""

from sqlalchemy import func

from ..extensions import db
from ..models import Tag, prompt_tags
from .base_repository import BaseRepository


class TagRepository(BaseRepository):
    model = Tag

    @staticmethod
    def by_ids(ids):
        return db.session.scalars(db.select(Tag).where(Tag.id.in_(ids))).all()

    @staticmethod
    def list_all():
        return db.session.scalars(db.select(Tag).order_by(Tag.name)).all()

    @staticmethod
    def by_id_order():
        return db.session.scalars(db.select(Tag).order_by(Tag.id)).all()

    @staticmethod
    def usage_counts():
        rows = db.session.execute(
            db.select(prompt_tags.c.tag_id, func.count()).group_by(prompt_tags.c.tag_id)
        ).all()
        return {tag_id: count for tag_id, count in rows}

    @staticmethod
    def in_use(tag_id):
        return db.session.scalar(
            db.select(prompt_tags.c.tag_id).where(prompt_tags.c.tag_id == tag_id).limit(1)
        ) is not None

    @staticmethod
    def name_taken(name, ignore_id=None):
        query = db.select(Tag.id).where(func.lower(Tag.name) == name.lower())
        if ignore_id is not None:
            query = query.where(Tag.id != ignore_id)
        return db.session.scalar(query) is not None
