"""Named input presets scoped to one user and one prompt."""

from sqlalchemy import func

from ..extensions import db
from ..models import WorkbenchPreset
from .base_repository import BaseRepository


class WorkbenchPresetRepository(BaseRepository):
    model = WorkbenchPreset

    @staticmethod
    def _scope(user_id, prompt_id):
        return (WorkbenchPreset.user_id == user_id, WorkbenchPreset.prompt_id == prompt_id)

    @classmethod
    def for_prompt(cls, user_id, prompt_id):
        return db.session.scalars(
            db.select(WorkbenchPreset)
            .where(*cls._scope(user_id, prompt_id))
            .order_by(WorkbenchPreset.updated_at.desc(), WorkbenchPreset.id.desc())
        ).all()

    @classmethod
    def name_taken(cls, user_id, prompt_id, name):
        return db.session.scalar(
            db.select(WorkbenchPreset.id).where(
                *cls._scope(user_id, prompt_id), func.lower(WorkbenchPreset.name) == name.lower()
            )
        ) is not None

    @classmethod
    def count(cls, user_id, prompt_id):
        return db.session.scalar(
            db.select(func.count(WorkbenchPreset.id)).where(*cls._scope(user_id, prompt_id))
        )
