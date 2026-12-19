"""PromptService (Design Figure 3) - author, publish and manage prompts (FR-04 to FR-07, UC-07, UC-08).

Implemented now: create_draft(), update_draft(), delete_draft(), publish(), archive(),
restore() and sync_variables(), plus the lookup, list and lock helpers the controllers use.
Still to add for FR-14: fork().
"""

from sqlalchemy.exc import SQLAlchemyError

from ..extensions import db
from ..models import Prompt, PromptVariable, PromptVersion, Tag
from ..models.enums import PromptStatus, TargetModel, VarType
from ..models.validators import extract_variable_names
from .errors import ValidationError

MAX_TAG_ID = 2_147_483_647  # PostgreSQL INTEGER maximum
MAX_VARIABLES = 10
NOT_A_DRAFT = "This prompt is no longer a draft. Reload the page."


class PromptService:
    @staticmethod
    def get_prompt(prompt_id, for_update=False):
        """Return the prompt with this ID, or None.

        With for_update, the row is read again from the database and locked until
        the transaction ends, so the publish checks see the saved data.
        """
        query = db.select(Prompt).where(Prompt.id == prompt_id)
        if for_update:
            query = query.with_for_update().execution_options(populate_existing=True)
        return db.session.scalars(query).one_or_none()

    @staticmethod
    def lock_draft(prompt_id, owner):
        """Read the owner's draft again and lock its row until publish() ends the transaction.

        Returns None, with the lock released, when the prompt is gone or is no longer
        this owner's draft (for example, another request published it first).
        """
        prompt = PromptService.get_prompt(prompt_id, for_update=True)
        if prompt is None or prompt.owner_id != owner.id or prompt.status != PromptStatus.DRAFT:
            db.session.rollback()
            return None
        return prompt

    @staticmethod
    def release_lock():
        """End the open transaction without saving, so a row lock is not held while a page renders."""
        db.session.rollback()

    @staticmethod
    def lock_published(prompt):
        """Verify the persisted status and serialize version writes for this prompt."""
        _write_status(prompt, PromptStatus.PUBLISHED, PromptStatus.PUBLISHED)
        db.session.expire(prompt)

    @staticmethod
    def list_my_prompts(owner, status):
        """The owner's prompts with one status, newest first (My Prompts tabs)."""
        return db.session.scalars(
            db.select(Prompt)
            .where(Prompt.owner_id == owner.id, Prompt.status == status)
            .order_by(Prompt.created_at.desc(), Prompt.id.desc())
        ).all()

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
    def publish(prompt):
        """Set a validated draft to Published; its working version 1 becomes final (Design Figure 6).

        Call lock_draft() and VersionService.validate_for_publish() first, in the same
        transaction. The status is checked again in the UPDATE because SQLite ignores FOR UPDATE.
        """
        try:
            changed = db.session.execute(
                db.update(Prompt)
                .where(Prompt.id == prompt.id, Prompt.status == PromptStatus.DRAFT)
                .values(status=PromptStatus.PUBLISHED)
                .execution_options(synchronize_session=False)
            )
            if changed.rowcount != 1:
                raise ValidationError({"status": NOT_A_DRAFT})
            db.session.commit()
        except (SQLAlchemyError, ValidationError):
            db.session.rollback()
            raise
        return prompt  # expired by the commit, so it reloads with the new status when read

    @staticmethod
    def archive(prompt):
        _change_status(prompt, PromptStatus.PUBLISHED, PromptStatus.ARCHIVED)

    @staticmethod
    def restore(prompt):
        _change_status(prompt, PromptStatus.ARCHIVED, PromptStatus.PUBLISHED)

    @staticmethod
    def sync_variables(version, names, settings):
        """Match the version's variables to the placeholder names, keeping existing settings."""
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


def _change_status(prompt, expected_status, new_status):
    try:
        _write_status(prompt, expected_status, new_status)
        db.session.commit()
    except (SQLAlchemyError, ValidationError):
        db.session.rollback()
        raise


def _write_status(prompt, expected_status, new_status, message=None):
    result = db.session.execute(
        db.update(Prompt)
        .where(Prompt.id == prompt.id, Prompt.status == expected_status)
        .values(status=new_status)
    )
    if result.rowcount != 1:
        raise ValidationError({
            "status": message or f"This action requires a prompt in the {expected_status.lower()} state.",
        })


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
        tags = resolve_tags(tag_ids)
        if tags is None:
            errors["tag_ids"] = "Select tags from the available list."

    variable_names = extract_variable_names(template_body)
    if len(variable_names) > MAX_VARIABLES:
        errors["variables"] = f"Use at most {MAX_VARIABLES} distinct variables."
    settings = validate_variable_settings(variable_names[:MAX_VARIABLES], variables or {}, errors)
    if errors:
        raise ValidationError(errors)

    try:
        if prompt.id is not None:
            # Check the status in the database, not the copy loaded earlier: another
            # request may have published this draft since. The UPDATE also holds the row.
            _write_status(prompt, PromptStatus.DRAFT, PromptStatus.DRAFT, NOT_A_DRAFT)
        version = prompt.latest_version()
        if version is None:
            version = PromptVersion(version_number=1)
            prompt.versions.append(version)

        prompt.title = title
        prompt.description = description or None
        prompt.target_model = target_model
        prompt.tags = tags
        version.template_body = template_body
        PromptService.sync_variables(version, variable_names, settings)
        db.session.add(prompt)
        db.session.commit()
    except (SQLAlchemyError, ValidationError):
        db.session.rollback()
        raise

    return prompt


def validate_variable_settings(names, submitted, errors):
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


def resolve_tags(tag_ids):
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
