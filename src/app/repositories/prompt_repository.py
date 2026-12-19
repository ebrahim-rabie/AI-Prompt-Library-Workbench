"""Prompt lookups and conditional writes shared by authoring and publishing."""

from sqlalchemy.orm import contains_eager, selectinload

from ..extensions import db
from ..models import Follow, Prompt, Tag, User
from ..models.enums import AccountStatus, PromptStatus
from .base_repository import BaseRepository
from .pagination import paginate_query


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
        """The prompt when the public may see it: Published and its owner not suspended (FR-19)."""
        return db.session.scalars(
            db.select(Prompt)
            .join(Prompt.owner)
            .where(
                Prompt.id == prompt_id,
                Prompt.status == PromptStatus.PUBLISHED,
                User.status == AccountStatus.ACTIVE,
            )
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

    @staticmethod
    def _public_query():
        return (
            Prompt.query
            .join(Prompt.owner)
            .filter(
                Prompt.status == PromptStatus.PUBLISHED,
                User.status == AccountStatus.ACTIVE,
            )
            .options(contains_eager(Prompt.owner), selectinload(Prompt.tags))
        )

    @classmethod
    def all_public(cls):
        return cls._public_query().all()

    @classmethod
    def search(cls, *, term, tag_ids, target_model, min_rating, sort_strategy, page, per_page, default_per_page):
        prompts = cls._public_query()
        if term:
            escaped_term = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{escaped_term}%"
            prompts = prompts.filter(
                Prompt.title.ilike(pattern, escape="\\")
                | Prompt.description.ilike(pattern, escape="\\")
                | Prompt.tags.any(Tag.name.ilike(pattern, escape="\\"))
            )

        for tag_id in tag_ids:
            prompts = prompts.filter(Prompt.tags.any(Tag.id == tag_id))

        if target_model:
            prompts = prompts.filter(Prompt.target_model == target_model)

        if min_rating is not None:
            prompts = prompts.filter(Prompt.average_rating >= min_rating)

        prompts = sort_strategy.apply(prompts)

        return paginate_query(
            prompts, page=page, per_page=per_page, default_per_page=default_per_page
        )

    @classmethod
    def public_page(cls, *, page, per_page, default_per_page, author_id=None, follower_id=None):
        query = cls._public_query()
        if author_id is not None:
            query = query.filter(Prompt.owner_id == author_id)
        if follower_id is not None:
            query = query.join(Follow, Follow.author_id == Prompt.owner_id).filter(Follow.follower_id == follower_id)
        query = cls.newest_first(query)
        return paginate_query(query, page=page, per_page=per_page, default_per_page=default_per_page)

    @staticmethod
    def forked_origin_ids(owner_id):
        return set(db.session.scalars(
            db.select(Prompt.original_prompt_id).where(
                Prompt.owner_id == owner_id, Prompt.original_prompt_id.is_not(None)
            )
        ))

    @staticmethod
    def with_tags(prompt_ids):
        return db.session.scalars(
            db.select(Prompt).where(Prompt.id.in_(prompt_ids)).options(selectinload(Prompt.tags))
        ).all()

    @staticmethod
    def increment_forks(prompt_id):
        result = db.session.execute(
            db.update(Prompt)
            .where(Prompt.id == prompt_id, Prompt.status == PromptStatus.PUBLISHED)
            .values(fork_count=Prompt.fork_count + 1)
        )
        return result.rowcount == 1

    @staticmethod
    def newest_first(query, *priority_columns):
        """Break ties by creation time and ID for stable page boundaries."""
        columns = (*priority_columns, Prompt.created_at, Prompt.id)
        return query.order_by(*(column.desc() for column in columns))

    @staticmethod
    def published_count():
        return Prompt.query.filter_by(status=PromptStatus.PUBLISHED).count()
