"""VersionService (Design Figure 3) - versions and the publish checks (UC-09, FR-07).

Implemented now: validate_for_publish(), which PromptController calls before
PromptService.publish() (Design Figure 6), and publish_problems_in_form() for editor
fields that could not be saved.
FR-08 adds new versions, history and rollback for published prompts.
"""
import re

from sqlalchemy.exc import SQLAlchemyError

from ..extensions import db
from ..models import PromptVersion
from ..models.enums import TargetModel
from ..models.validators import PLACEHOLDER_RE, extract_variable_names
from .errors import ValidationError
from .prompt_service import MAX_VARIABLES, PromptService, resolve_tags, validate_variable_settings

# Every {{...}}, valid or not; a name longer than MAX_NAME_LENGTH is reported as invalid.
ANY_PLACEHOLDER_RE = re.compile(r"\{\{([^{}]*)\}\}")
VARIABLE_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
MAX_TAGS = 5
MAX_NAME_LENGTH = 50
MAX_CHANGE_NOTE_LENGTH = 255


class VersionService:
    @staticmethod
    def create_version(
        prompt, *, title, description="", target_model="", template_body="", tag_ids=(),
        variables=None, change_note="",
    ):
        """Validate a published edit, then append its own text and variables."""
        title = (title or "").strip()
        description = (description or "").strip()
        template_body = template_body or ""
        change_note = (change_note or "").strip()
        names = extract_variable_names(template_body)
        errors = _publish_errors(
            title=title, description=description, target_model=target_model,
            tag_count=len(tag_ids), body=template_body, names=names, require_working_copy=False,
        )
        if 1 <= len(tag_ids) <= MAX_TAGS:
            tags = resolve_tags(tag_ids)
            if tags is None:
                errors["tag_ids"] = "Select tags from the available list."
        if len(change_note) > MAX_CHANGE_NOTE_LENGTH:
            errors["change_note"] = f"Keep the change note to {MAX_CHANGE_NOTE_LENGTH} characters or fewer."
        submitted = validate_variable_settings(names[:MAX_VARIABLES], variables or {}, errors)
        if errors:
            raise ValidationError(errors)

        try:
            PromptService.lock_published(prompt)
            previous = prompt.latest_version()
            if previous is None:
                raise ValidationError({"status": "This published prompt has no version to edit."})

            settings = _variable_settings(previous)
            settings.update(submitted)
            version = PromptVersion(
                version_number=previous.version_number + 1,
                template_body=template_body,
                change_note=change_note or None,
            )
            PromptService.sync_variables(version, names, settings)
            prompt.versions.append(version)
            prompt.title = title
            prompt.description = description
            prompt.target_model = target_model
            prompt.tags = tags
            db.session.commit()
        except (SQLAlchemyError, ValidationError):
            db.session.rollback()
            raise
        return version

    @staticmethod
    def get_history(prompt):
        """Return saved versions newest first."""
        return list(reversed(prompt.versions))

    @staticmethod
    def get_version(prompt, version_number):
        """Look up a version number within this prompt's history."""
        return next((version for version in prompt.versions if version.version_number == version_number), None)

    @staticmethod
    def rollback_to(prompt, version_number):
        """Copy an older version into a new latest version of the published prompt."""
        try:
            PromptService.lock_published(prompt)
            source = VersionService.get_version(prompt, version_number)
            latest = prompt.latest_version()
            if source is None or source is latest:
                raise ValidationError({"version": "Choose an older version of this prompt."})

            restored = PromptVersion(
                version_number=latest.version_number + 1,
                template_body=source.template_body,
                change_note=f"Rolled back to version {source.version_number}.",
            )
            settings = _variable_settings(source)
            PromptService.sync_variables(restored, settings.keys(), settings)
            prompt.versions.append(restored)
            db.session.commit()
        except (SQLAlchemyError, ValidationError):
            db.session.rollback()
            raise
        return restored

    @staticmethod
    def validate_for_publish(prompt):
        """Run every UC-09 check on the saved draft and report all problems together.

        Raises ValidationError mapping each field to its messages; returns None when
        the draft can be published.
        """
        version = prompt.latest_version()
        errors = _publish_errors(
            title=prompt.title,
            description=prompt.description,
            target_model=prompt.target_model,
            tag_count=len(prompt.tags),
            version_number=version.version_number if version else None,
            body=version.template_body if version else "",
            names=[variable.name for variable in version.variables] if version else [],
        )
        if errors:
            raise ValidationError(errors)

    @staticmethod
    def publish_problems_in_form(values, version_number=1):
        """The same checks on editor fields that could not be saved, so the editor can
        list every problem at once (FR-07). Returns a field-to-message dict, empty when none."""
        body = values.get("template_body") or ""
        return _publish_errors(
            title=values.get("title"),
            description=values.get("description"),
            target_model=values.get("target_model"),
            tag_count=len(values.get("tag_ids") or ()),
            version_number=version_number,
            body=body,
            names=extract_variable_names(body),
        )


def _variable_settings(version):
    return {
        variable.name: (variable.label, variable.data_type, variable.default_value, variable.is_required)
        for variable in version.variables
    }


def _publish_errors(*, title, description, target_model, tag_count, body, names,
                    version_number=None, require_working_copy=True):
    errors = {}
    raw_title = title or ""
    raw_description = description or ""
    body = body or ""

    if len(raw_title.strip()) < 5:
        _add(errors, "title", "Enter a title between 5 and 100 characters.")
    if len(raw_title) > 100:
        _add(errors, "title", "Keep the title to 100 characters or fewer.")
    if not raw_description.strip():
        _add(errors, "description", "Enter a description.")
    if len(raw_description) > 500:
        _add(errors, "description", "Keep the description to 500 characters or fewer.")
    if target_model not in TargetModel.ALL:
        _add(errors, "target_model", "Choose a target model.")
    if not tag_count:
        _add(errors, "tag_ids", "Add at least one tag.")
    elif tag_count > MAX_TAGS:
        _add(errors, "tag_ids", f"Select no more than {MAX_TAGS} tags.")

    if require_working_copy and version_number != 1:
        _add(errors, "template_body", "This draft has no working version 1 to publish.")
    if not body.strip():
        _add(errors, "template_body", "Enter a non-empty template.")
    if len(body) > 5_000:
        _add(errors, "template_body", "Keep the template to 5,000 characters or fewer.")

    if len(names) > MAX_VARIABLES:
        _add(errors, "variable_names", f"Define no more than {MAX_VARIABLES} variables.")
    if any(len(name or "") > MAX_NAME_LENGTH or not VARIABLE_NAME_RE.fullmatch(name or "") for name in names):
        _add(errors, "variable_names",
             "Use up to 50 letters, digits, or underscores in variable names. "
             "Start each name with a letter or underscore.")
    if len(names) != len(set(names)):
        _add(errors, "variable_names", "Each variable name must be unique.")

    if any(len(name) > MAX_NAME_LENGTH or not VARIABLE_NAME_RE.fullmatch(name)
           for name in ANY_PLACEHOLDER_RE.findall(body)):
        _add(errors, "template_body", "Use valid placeholder names inside double braces.")
    placeholders = set(PLACEHOLDER_RE.findall(body))
    missing = sorted(placeholders - set(names))
    unused = sorted(set(names) - placeholders)
    if missing:
        _add(errors, "variable_names", "Add a variable for each placeholder: " + ", ".join(missing) + ".")
    if unused:
        _add(errors, "variable_names", "Remove variables that are not used: " + ", ".join(unused) + ".")
    return errors


def _add(errors, field, message):
    errors[field] = f"{errors[field]} {message}" if field in errors else message
