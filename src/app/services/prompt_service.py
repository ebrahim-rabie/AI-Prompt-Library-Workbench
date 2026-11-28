"""PromptService - create and edit prompt drafts (FR-04, UC-07)."""

from sqlalchemy.exc import SQLAlchemyError

from ..extensions import db
from ..models import Prompt, PromptVersion, Tag
from ..models.enums import PromptStatus, TargetModel
from .errors import ValidationError

MAX_TAG_ID = 2_147_483_647  # PostgreSQL INTEGER maximum


class PromptService:
    @staticmethod
    def create_draft(owner, *, title, description="", target_model="", template_body="", tag_ids=()):
        """Create a draft and its first working version for the signed-in owner."""
        prompt = Prompt(owner_id=owner.id, status=PromptStatus.DRAFT)
        return _save_draft(prompt, title, description, target_model, template_body, tag_ids)

    @staticmethod
    def update_draft(prompt, *, title, description="", target_model="", template_body="", tag_ids=()):
        """Save the editor's fields after the controller checks ownership."""
        if prompt.status != PromptStatus.DRAFT:
            raise ValidationError({"status": "Only drafts can be saved from the draft editor."})

        return _save_draft(prompt, title, description, target_model, template_body, tag_ids)


def _save_draft(prompt, title, description, target_model, template_body, tag_ids):
    title = (title or "").strip()
    description = (description or "").strip()
    template_body = template_body or ""
    target_model = target_model or None

    errors = {}
    if not 5 <= len(title) <= 100:
        errors["title"] = "Enter a title between 5 and 100 characters."
    if len(description) > 500:
        errors["description"] = "Keep the description to 500 characters or fewer."
    if len(template_body) > 5_000:
        errors["template_body"] = "Keep the template to 5,000 characters or fewer."
    if target_model is not None and target_model not in TargetModel.ALL:
        errors["target_model"] = "Choose a supported target model."
    if len(tag_ids) > 5:
        errors["tag_ids"] = "Select up to 5 tags."
    else:
        tags = _find_tags(tag_ids)
        if tags is None:
            errors["tag_ids"] = "Select tags from the available list."
    if errors:
        raise ValidationError(errors)

    try:
        version = prompt.latest_version()
        if version is None:
            version = PromptVersion(version_number=1)
            prompt.versions.append(version)

        prompt.title = title
        prompt.description = description or None
        prompt.target_model = target_model
        prompt.tags = tags
        version.template_body = template_body
        db.session.add(prompt)
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        raise

    return prompt


def _find_tags(tag_ids):
    """Resolve submitted IDs, returning None when an ID is invalid or missing."""
    try:
        ids = {int(str(tag_id)) for tag_id in tag_ids}
    except ValueError:
        return None

    if any(tag_id < 1 or tag_id > MAX_TAG_ID for tag_id in ids):
        return None
    if not ids:
        return []

    tags = db.session.scalars(db.select(Tag).where(Tag.id.in_(ids))).all()
    return tags if len(tags) == len(ids) else None
