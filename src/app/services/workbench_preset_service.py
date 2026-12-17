"""WorkbenchPresetService - save, load, and delete named Workbench input presets (Bonus FR-22)."""

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from ..extensions import db
from ..models import Prompt, WorkbenchPreset
from ..models.enums import AccountStatus, PromptStatus
from .errors import PromptNotAvailable, ValidationError

MAX_PRESETS_PER_PROMPT = 10
MAX_PRESET_NAME_LENGTH = 60
MAX_VALUE_LENGTH = 5_000


class PresetOwnershipError(Exception):
    """Raised when a user attempts to delete another user's saved preset."""


class WorkbenchPresetService:
    @staticmethod
    def _published_version(prompt_id):
        prompt = db.session.get(Prompt, prompt_id)
        if prompt is None or prompt.status != PromptStatus.PUBLISHED:
            raise PromptNotAvailable()
        if prompt.owner is None or prompt.owner.status != AccountStatus.ACTIVE:
            raise PromptNotAvailable()
        version = prompt.latest_version()
        if version is None:
            raise PromptNotAvailable()
        return version

    @staticmethod
    def list_presets(user, prompt_id):
        """Return all presets saved by ``user`` for a published prompt, newest first."""
        WorkbenchPresetService._published_version(prompt_id)
        return db.session.scalars(
            db.select(WorkbenchPreset)
            .where(WorkbenchPreset.user_id == user.id, WorkbenchPreset.prompt_id == prompt_id)
            .order_by(WorkbenchPreset.updated_at.desc(), WorkbenchPreset.id.desc())
        ).all()

    @staticmethod
    def save_preset(user, prompt_id, name, values):
        """Validate and save a named set of Workbench variable values for ``user``."""
        version = WorkbenchPresetService._published_version(prompt_id)
        clean_name = (name or "").strip()
        errors = {}
        if not 1 <= len(clean_name) <= MAX_PRESET_NAME_LENGTH:
            errors["name"] = f"Enter a preset name between 1 and {MAX_PRESET_NAME_LENGTH} characters."

        if not isinstance(values, dict):
            errors["values"] = "Send variable values as an object."
        else:
            allowed_names = {var.name for var in version.variables}
            clean_values = {}
            for var_name in allowed_names:
                raw = values.get(var_name, "")
                if raw is None:
                    raw = ""
                if not isinstance(raw, str):
                    errors["values"] = "Every preset value must be text."
                    break
                if len(raw) > MAX_VALUE_LENGTH:
                    errors["values"] = f"Keep each preset value to {MAX_VALUE_LENGTH:,} characters or fewer."
                    break
                clean_values[var_name] = raw

        if not errors:
            duplicate = db.session.scalar(
                db.select(WorkbenchPreset.id).where(
                    WorkbenchPreset.user_id == user.id,
                    WorkbenchPreset.prompt_id == prompt_id,
                    func.lower(WorkbenchPreset.name) == clean_name.lower(),
                )
            )
            if duplicate is not None:
                errors["name"] = "You already have a preset with this name for this prompt."

            count = db.session.scalar(
                db.select(func.count(WorkbenchPreset.id)).where(
                    WorkbenchPreset.user_id == user.id,
                    WorkbenchPreset.prompt_id == prompt_id,
                )
            )
            if count >= MAX_PRESETS_PER_PROMPT:
                errors["name"] = f"You can save at most {MAX_PRESETS_PER_PROMPT} presets per prompt."

        if errors:
            raise ValidationError(errors)

        preset = WorkbenchPreset(user_id=user.id, prompt_id=prompt_id, name=clean_name)
        preset.values = clean_values
        try:
            db.session.add(preset)
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            raise ValidationError({"name": "You already have a preset with this name for this prompt."}) from None
        except SQLAlchemyError:
            db.session.rollback()
            raise
        return preset

    @staticmethod
    def delete_preset(user, prompt_id, preset_id):
        """Delete a preset owned by ``user``. Returns None if missing, raises PresetOwnershipError if not owner."""
        preset = db.session.get(WorkbenchPreset, preset_id)
        if preset is None or preset.prompt_id != prompt_id:
            return None
        if preset.user_id != user.id:
            raise PresetOwnershipError("You can only delete your own presets.")
        try:
            db.session.delete(preset)
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            raise
        return True
