"""Business rules for publishing saved prompt drafts (FR-07)."""
import re

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError

from ..extensions import db
from ..models import Prompt
from ..models.enums import PromptStatus, TargetModel
from .errors import ValidationError

PLACEHOLDER_RE = re.compile(r"\{\{([A-Za-z_][A-Za-z0-9_]*)\}\}")
VARIABLE_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class PromptPublishService:
    @staticmethod
    def publish(prompt_id, owner_id):
        """Validate a saved draft and atomically publish its existing working version 1."""
        prompt = db.session.execute(
            select(Prompt).where(Prompt.id == prompt_id).with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        if prompt is None or prompt.owner_id != owner_id:
            return None
        if prompt.status != PromptStatus.DRAFT:
            raise ValidationError({"status": "Only a draft can be published."})

        errors = {}
        raw_title = prompt.title or ""
        raw_description = prompt.description or ""
        title = raw_title.strip()
        description = raw_description.strip()
        template = prompt.latest_version()
        body = template.template_body if template else ""

        if len(title) < 5:
            errors["title"] = "Enter a title between 5 and 100 characters."
        if len(raw_title) > 100:
            errors["title"] = _append_error(errors.get("title"), "Keep the title to 100 characters or fewer.")
        if not description:
            errors["description"] = "Enter a description."
        if len(raw_description) > 500:
            errors["description"] = _append_error(
                errors.get("description"), "Keep the description to 500 characters or fewer."
            )
        if prompt.target_model not in TargetModel.ALL:
            errors["target_model"] = "Choose a target model."
        if not prompt.tags:
            errors["tag_ids"] = "Add at least one tag."
        elif len(prompt.tags) > 5:
            errors["tag_ids"] = "Select no more than 5 tags."
        if template is None or template.version_number != 1:
            errors["template_body"] = "This draft has no working version 1 to publish."
        if not body.strip():
            errors["template_body"] = _append_error(
                errors.get("template_body"), "Enter a non-empty template."
            )
        if len(body) > 5_000:
            errors["template_body"] = _append_error(
                errors.get("template_body"), "Keep the template to 5,000 characters or fewer."
            )

        variables = template.variables if template else []
        names = [variable.name for variable in variables]
        if len(names) > 10:
            errors["variable_names"] = _append_error(
                errors.get("variable_names"), "Define no more than 10 variables."
            )
        if any(len(name or "") > 50 or not VARIABLE_NAME_RE.fullmatch(name or "") for name in names):
            errors["variable_names"] = _append_error(
                errors.get("variable_names"),
                "Use up to 50 letters, digits, or underscores in variable names. "
                "Start each name with a letter or underscore."
            )
        if len(names) != len(set(names)):
            errors["variable_names"] = _append_error(
                errors.get("variable_names"), "Each variable name must be unique."
            )

        placeholders = set(PLACEHOLDER_RE.findall(body))
        malformed = re.findall(r"\{\{([^{}]*)\}\}", body)
        if any(not VARIABLE_NAME_RE.fullmatch(name) for name in malformed):
            errors["template_body"] = _append_error(
                errors.get("template_body"), "Use valid placeholder names inside double braces."
            )
        missing = sorted(placeholders - set(names))
        unused = sorted(set(names) - placeholders)
        if missing:
            errors["variable_names"] = _append_error(
                errors.get("variable_names"), "Add a variable for each placeholder: " + ", ".join(missing) + "."
            )
        if unused:
            errors["variable_names"] = _append_error(
                errors.get("variable_names"), "Remove variables that are not used: " + ", ".join(unused) + "."
            )

        if errors:
            raise ValidationError(errors)

        try:
            # Check the status again because SQLite ignores FOR UPDATE.
            changed = db.session.execute(
                update(Prompt).where(
                    Prompt.id == prompt.id,
                    Prompt.owner_id == owner_id,
                    Prompt.status == PromptStatus.DRAFT,
                ).values(status=PromptStatus.PUBLISHED).execution_options(synchronize_session=False)
            )
            if changed.rowcount != 1:
                db.session.rollback()
                raise ValidationError({"status": "This draft has already been published. Reload the page."})
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            raise

        return prompt


def _append_error(existing, message):
    return f"{existing} {message}" if existing else message
