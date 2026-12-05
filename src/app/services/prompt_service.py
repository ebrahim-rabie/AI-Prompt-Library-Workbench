"""PromptService - author and manage prompts (FR-04 to FR-06, UC-07)."""

from sqlalchemy.exc import SQLAlchemyError

from ..extensions import db
from ..models import Prompt, PromptVariable, PromptVersion, Tag
from ..models.enums import PromptStatus, TargetModel, VarType
from ..models.validators import extract_variable_names
from .errors import ValidationError

MAX_TAG_ID = 2_147_483_647  # PostgreSQL INTEGER maximum
MAX_VARIABLES = 10


class PromptService:
    @staticmethod
    def create_draft(
        owner, *, title, description="", target_model="", template_body="", tag_ids=(), variables=None,
    ):
        """Create a draft and its first working version for the signed-in owner."""
        prompt = Prompt(owner_id=owner.id, status=PromptStatus.DRAFT)
        return _save_draft(prompt, title, description, target_model, template_body, tag_ids, variables)

    @staticmethod
    def update_draft(
        prompt, *, title, description="", target_model="", template_body="", tag_ids=(), variables=None,
    ):
        """Save the editor's fields after the controller checks ownership."""
        if prompt.status != PromptStatus.DRAFT:
            raise ValidationError({"status": "Only drafts can be saved from the draft editor."})

        return _save_draft(prompt, title, description, target_model, template_body, tag_ids, variables)

    @staticmethod
    def delete_draft(prompt):
        try:
            # Check the status in the database and hold the row until deletion commits.
            _write_status(prompt, PromptStatus.DRAFT, PromptStatus.DRAFT)
            db.session.delete(prompt)
            db.session.commit()
        except (SQLAlchemyError, ValidationError):
            db.session.rollback()
            raise

    @staticmethod
    def archive_prompt(prompt):
        _change_status(prompt, PromptStatus.PUBLISHED, PromptStatus.ARCHIVED)

    @staticmethod
    def restore_prompt(prompt):
        _change_status(prompt, PromptStatus.ARCHIVED, PromptStatus.PUBLISHED)


def _change_status(prompt, expected_status, new_status):
    try:
        _write_status(prompt, expected_status, new_status)
        db.session.commit()
    except (SQLAlchemyError, ValidationError):
        db.session.rollback()
        raise


def _write_status(prompt, expected_status, new_status):
    result = db.session.execute(
        db.update(Prompt)
        .where(Prompt.id == prompt.id, Prompt.status == expected_status)
        .values(status=new_status)
    )
    if result.rowcount != 1:
        raise ValidationError({"status": f"This action requires a prompt in the {expected_status.lower()} state."})


def _save_draft(prompt, title, description, target_model, template_body, tag_ids, variables):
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

    variable_names = extract_variable_names(template_body)
    if len(variable_names) > MAX_VARIABLES:
        errors["variables"] = f"Use at most {MAX_VARIABLES} distinct variables."
    settings = _validate_variable_settings(variable_names[:MAX_VARIABLES], variables or {}, errors)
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
        _sync_variables(version, variable_names, settings)
        db.session.add(prompt)
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        raise

    return prompt


def _validate_variable_settings(names, submitted, errors):
    settings = {}
    for name in names:
        if name not in submitted:
            continue

        fields = submitted[name]
        label = (fields.get("label") or "").strip() or name
        data_type = fields.get("data_type", VarType.TEXT)
        default_value = fields.get("default_value") or None
        is_required = fields.get("is_required", False)
        prefix = f"variables[{name}]"
        if len(label) > 100:
            errors[f"{prefix}[label]"] = "Keep the label to 100 characters or fewer."
        if data_type not in VarType.ALL:
            errors[f"{prefix}[data_type]"] = "Choose Text, Long Text, or Number."
        if default_value is not None and len(default_value) > 500:
            errors[f"{prefix}[default_value]"] = "Keep the default to 500 characters or fewer."
        settings[name] = label, data_type, default_value, is_required
    return settings


def _sync_variables(version, names, settings):
    existing = {variable.name: variable for variable in version.variables}
    variables = []
    for name in names:
        variable = existing.get(name)
        if variable is None:
            variable = PromptVariable(name=name, label=name)
        if name in settings:
            variable.label, variable.data_type, variable.default_value, variable.is_required = settings[name]
        variables.append(variable)

    version.variables = variables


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
