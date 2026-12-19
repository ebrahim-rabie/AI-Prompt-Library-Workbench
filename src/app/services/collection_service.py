"""CollectionService (Design Figure 3) - personal collections (FR-15, UC-14).

Registration still creates Favorites through ensure_favorites().
"""
from ..models import FAVORITES_NAME, Collection
from ..repositories.collection_repository import CollectionRepository
from ..repositories.transaction import transaction
from ..repositories.user_repository import UserRepository
from .errors import ValidationError
from .prompt_service import PromptService

MAX_COLLECTIONS = 20
MAX_COLLECTION_NAME_LENGTH = 50
MAX_COLLECTION_DESCRIPTION_LENGTH = 255


class CollectionService:
    @staticmethod
    def list_collections(user):
        return CollectionRepository.list_for_user(user)

    @staticmethod
    def get_collection(collection_id):
        return CollectionRepository.get(collection_id)

    @staticmethod
    def ensure_favorites(user):
        """Give the user their fixed Favorites collection if they do not have one yet.

        Does not commit: the caller's transaction saves it together with the user.
        """
        favorites = CollectionRepository.favorites(user)
        if favorites is None:
            favorites = Collection(name=FAVORITES_NAME, is_default=True)
            user.collections.append(favorites)
        return favorites

    @staticmethod
    def create(user, name, description=""):
        name, description = _validate_fields(name, description)
        with transaction():
            UserRepository.lock_for_collection_creation(user.id)
            if CollectionRepository.count_for_user(user) >= MAX_COLLECTIONS:
                raise ValidationError({"collection": f"You can have up to {MAX_COLLECTIONS} collections."})

            collection = Collection(user=user, name=name, description=description)
            CollectionRepository.add(collection)
        return collection

    @staticmethod
    def rename(collection, name):
        name, _ = _validate_fields(name)
        _require_custom(collection)
        with transaction():
            if not CollectionRepository.rename_custom(collection.id, name):
                raise ValidationError({"collection": "This collection is no longer available."})

    @staticmethod
    def delete(collection):
        _require_custom(collection)
        with transaction():
            if not CollectionRepository.delete_custom(collection.id):
                raise ValidationError({"collection": "This collection is no longer available."})

    @staticmethod
    def list_saved_prompts(collection):
        return CollectionRepository.list_saved_prompts(collection)

    @staticmethod
    def add_prompt(collection, prompt):
        with transaction():
            PromptService.lock_published(prompt)
            if CollectionRepository.contains_prompt(collection, prompt.id):
                raise ValidationError({"prompt": "This prompt is already in that collection."})
            CollectionRepository.add_prompt(collection, prompt)

    @staticmethod
    def remove_prompt(collection, prompt_id):
        with transaction():
            if not CollectionRepository.remove_prompt(collection.id, prompt_id):
                raise ValidationError({"prompt": "This prompt is no longer in that collection."})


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


def _require_custom(collection):
    if collection.is_default:
        raise ValidationError({"collection": "Favorites cannot be renamed or deleted."})
