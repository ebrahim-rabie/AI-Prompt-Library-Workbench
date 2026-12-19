"""Prompt lookups and conditional writes shared by authoring and publishing."""

from ..extensions import db
from ..models import Prompt
from ..models.enums import PromptStatus
from .base_repository import BaseRepository


class PromptRepository(BaseRepository):
    model = Prompt

    @staticmethod
    def find(prompt_id, *, for_update=False):
        query = db.select(Prompt).where(Prompt.id == prompt_id)
        if for_update:
            query = query.with_for_update().execution_options(populate_existing=True)
        return db.session.scalars(query).one_or_none()

    @staticmethod
    def published(prompt_id):
        return db.session.scalars(
            db.select(Prompt).where(Prompt.id == prompt_id, Prompt.status == PromptStatus.PUBLISHED)
        ).one_or_none()

    @staticmethod
    def for_owner(owner_id, status):
        return db.session.scalars(
            db.select(Prompt)
            .where(Prompt.owner_id == owner_id, Prompt.status == status)
            .order_by(Prompt.created_at.desc(), Prompt.id.desc())
        ).all()

    @staticmethod
    def write_status(prompt_id, expected_status, new_status):
        """A same-status write also locks the row on databases that ignore FOR UPDATE."""
        result = db.session.execute(
            db.update(Prompt)
            .where(Prompt.id == prompt_id, Prompt.status == expected_status)
            .values(status=new_status)
            .execution_options(synchronize_session=False)
        )
        return result.rowcount == 1

    @staticmethod
    def expire(prompt):
        db.session.expire(prompt)
