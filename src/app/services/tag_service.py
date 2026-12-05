"""TagService (Design Figure 3) - the tag list (FR-05, FR-20).

Implemented now: list_all(), which the draft editor uses for its tag choices.
Still to add for FR-20: add(), rename(), delete_if_unused().
"""
from ..extensions import db
from ..models import Tag


class TagService:
    @staticmethod
    def list_all():
        """Every tag, sorted by name."""
        return db.session.scalars(db.select(Tag).order_by(Tag.name)).all()
