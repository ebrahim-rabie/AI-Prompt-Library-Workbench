"""ForkService - fork another user's published prompt into a personal draft (FR-14, UC-13)."""

from sqlalchemy.exc import SQLAlchemyError

from ..extensions import db
from ..models import Prompt, PromptVariable, PromptVersion
from ..models.enums import AccountStatus, PromptStatus
from .errors import PromptNotAvailable


class ForkNotAllowed(Exception):
    """Raised when a user tries to fork their own prompt."""


class ForkService:
    @staticmethod
    def get_source_prompt(prompt_id):
        """Return the Prompt for ``prompt_id`` or None if it does not exist."""
        return db.session.get(Prompt, prompt_id)

    @staticmethod
    def fork_prompt(prompt_id, user):
        """Copy a published prompt owned by someone else into a new Draft owned by ``user``.

        Copies the latest version's template body and variables, tags, title,
        description, and target model, links ``original_prompt_id``, and
        atomically increments the source prompt's ``fork_count`` in one
        transaction.
        """
        source = db.session.get(Prompt, prompt_id)
        if source is None:
            raise PromptNotAvailable()
        if source.owner_id == user.id:
            raise ForkNotAllowed("You cannot fork your own prompt.")

        owner_active = source.owner is not None and source.owner.status == AccountStatus.ACTIVE
        latest_version = source.latest_version()
        if source.status != PromptStatus.PUBLISHED or not owner_active or latest_version is None:
            raise PromptNotAvailable()

        source_tags = list(source.tags)
        source_variables = list(latest_version.variables)
        source_title = source.title
        source_description = source.description
        source_target_model = source.target_model
        source_body = latest_version.template_body

        try:
            # Re-verify Published status and increment fork_count atomically in SQL.
            updated = db.session.execute(
                db.update(Prompt)
                .where(Prompt.id == source.id, Prompt.status == PromptStatus.PUBLISHED)
                .values(fork_count=Prompt.fork_count + 1)
            )
            if updated.rowcount != 1:
                db.session.rollback()
                raise PromptNotAvailable()

            forked = Prompt(
                owner_id=user.id,
                original_prompt_id=source.id,
                title=source_title,
                description=source_description,
                target_model=source_target_model,
                status=PromptStatus.DRAFT,
                tags=source_tags,
            )
            forked_version = PromptVersion(
                version_number=1,
                template_body=source_body,
            )
            for variable in source_variables:
                forked_version.variables.append(
                    PromptVariable(
                        name=variable.name,
                        label=variable.label,
                        data_type=variable.data_type,
                        default_value=variable.default_value,
                        is_required=variable.is_required,
                    )
                )
            forked.versions.append(forked_version)

            db.session.add(forked)
            db.session.commit()
        except (SQLAlchemyError, PromptNotAvailable):
            db.session.rollback()
            raise

        return forked
