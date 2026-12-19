"""CollectionService (Design Figure 3) - personal collections (FR-15, UC-14).

Registration still creates Favorites through ensure_favorites().
"""
from sqlalchemy.exc import SQLAlchemyError

from ..extensions import db
from ..models import FAVORITES_NAME, Collection, Prompt, User, collection_prompts
from .errors import ValidationError
from .prompt_service import PromptService

MAX_COLLECTIONS = 20
MAX_COLLECTION_NAME_LENGTH = 50
MAX_COLLECTION_DESCRIPTION_LENGTH = 255


class CollectionService:
    @staticmethod
    def list_collections(user):
        return user.collections.order_by(Collection.is_default.desc(), Collection.name, Collection.id).all()

    @staticmethod
    def get_collection(collection_id):
        return db.session.get(Collection, collection_id)

    @staticmethod
    def ensure_favorites(user):
        """Give the user their fixed Favorites collection if they do not have one yet.

        Does not commit: the caller's transaction saves it together with the user.
        """
        for collection in user.collections:
            if collection.is_default:
                return collection
        favorites = Collection(name=FAVORITES_NAME, is_default=True)
        user.collections.append(favorites)
        return favorites

    @staticmethod
    def create(user, name, description=""):
        name, description = _validate_fields(name, description)
        try:
            # Serialize the count and insert for this owner, including on SQLite.
            db.session.execute(
                db.update(User).where(User.id == user.id).values(registered_at=User.registered_at)
                .execution_options(synchronize_session=False)
            )
            if user.collections.count() >= MAX_COLLECTIONS:
                raise ValidationError({"collection": f"You can have up to {MAX_COLLECTIONS} collections."})

            collection = Collection(user=user, name=name, description=description)
            db.session.add(collection)
            db.session.commit()
        except (SQLAlchemyError, ValidationError):
            db.session.rollback()
            raise
        return collection

    @staticmethod
    def rename(collection, name):
        name, _ = _validate_fields(name)
        _write_collection(collection, db.update(Collection).values(name=name))

    @staticmethod
    def delete(collection):
        # The collection foreign key cascades to saved links only.
        _write_collection(collection, db.delete(Collection))

    @staticmethod
    def list_saved_prompts(collection):
        return collection.prompts.order_by(collection_prompts.c.added_at.desc(), Prompt.id.desc()).all()

    @staticmethod
    def add_prompt(collection, prompt):
        try:
            # Keep the prompt published and serialize duplicate adds until commit.
            PromptService.lock_published(prompt)
            if collection.prompts.filter(Prompt.id == prompt.id).first() is not None:
                raise ValidationError({"prompt": "This prompt is already in that collection."})
            collection.prompts.append(prompt)
            db.session.commit()
        except (SQLAlchemyError, ValidationError):
            db.session.rollback()
            raise

    @staticmethod
    def remove_prompt(collection, prompt_id):
        try:
            result = db.session.execute(
                db.delete(collection_prompts).where(
                    collection_prompts.c.collection_id == collection.id,
                    collection_prompts.c.prompt_id == prompt_id,
                )
            )
            if result.rowcount != 1:
                raise ValidationError({"prompt": "This prompt is no longer in that collection."})
            db.session.commit()
        except (SQLAlchemyError, ValidationError):
            db.session.rollback()
            raise


def _validate_fields(name, description=""):
    name = (name or "").strip()
    description = (description or "").strip()
    errors = {}
    if not 1 <= len(name) <= MAX_COLLECTION_NAME_LENGTH:
        errors["name"] = f"Enter a name between 1 and {MAX_COLLECTION_NAME_LENGTH} characters."
    if len(description) > MAX_COLLECTION_DESCRIPTION_LENGTH:
        errors["description"] = f"Keep the description to {MAX_COLLECTION_DESCRIPTION_LENGTH} characters or fewer."
    if errors:
        raise ValidationError(errors)
    return name, description or None


def _write_collection(collection, statement):
    if collection.is_default:
        raise ValidationError({"collection": "Favorites cannot be renamed or deleted."})
    try:
        result = db.session.execute(
            statement.where(Collection.id == collection.id, Collection.is_default.is_(False))
        )
        if result.rowcount != 1:
            raise ValidationError({"collection": "This collection is no longer available."})
        db.session.commit()
    except (SQLAlchemyError, ValidationError):
        db.session.rollback()
        raise
