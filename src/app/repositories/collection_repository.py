"""Personal collections and saved prompt links."""

from ..extensions import db
from ..models import Collection, Prompt, collection_prompts
from .base_repository import BaseRepository


class CollectionRepository(BaseRepository):
    model = Collection

    @staticmethod
    def list_for_user(user):
        return user.collections.order_by(Collection.is_default.desc(), Collection.name, Collection.id).all()

    @staticmethod
    def count_for_user(user):
        return user.collections.count()

    @staticmethod
    def favorites(user):
        # Registration can call this before the new user has an ID.
        return next((item for item in user.collections if item.is_default), None)

    @staticmethod
    def rename_custom(collection_id, name):
        result = db.session.execute(
            db.update(Collection).where(Collection.id == collection_id, Collection.is_default.is_(False))
            .values(name=name)
        )
        return result.rowcount == 1

    @staticmethod
    def delete_custom(collection_id):
        result = db.session.execute(
            db.delete(Collection).where(Collection.id == collection_id, Collection.is_default.is_(False))
        )
        return result.rowcount == 1

    @staticmethod
    def list_saved_prompts(collection):
        return collection.prompts.order_by(collection_prompts.c.added_at.desc(), Prompt.id.desc()).all()

    @staticmethod
    def contains_prompt(collection, prompt_id):
        return collection.prompts.filter(Prompt.id == prompt_id).first() is not None

    @staticmethod
    def add_prompt(collection, prompt):
        collection.prompts.append(prompt)

    @staticmethod
    def remove_prompt(collection_id, prompt_id):
        result = db.session.execute(
            db.delete(collection_prompts).where(
                collection_prompts.c.collection_id == collection_id,
                collection_prompts.c.prompt_id == prompt_id,
            )
        )
        return result.rowcount == 1

    @staticmethod
    def saved_prompt_ids(user_id):
        return set(db.session.scalars(
            db.select(collection_prompts.c.prompt_id)
            .join(Collection, Collection.id == collection_prompts.c.collection_id)
            .where(Collection.user_id == user_id)
        ))
