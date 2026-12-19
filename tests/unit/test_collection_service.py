"""Business rules for managing collections (FR-15)."""

import pytest

from app.services.collection_service import CollectionService
from app.services.errors import ValidationError


def test_create_and_rename_normalize_collection_fields(make_user):
    user = make_user()
    collection = CollectionService.create(user, "  Study  ", "  Course prompts  ")
    assert collection.name == "Study" and collection.description == "Course prompts"
    assert [item.name for item in CollectionService.list_collections(user)] == ["Favorites", "Study"]

    CollectionService.rename(collection, "x" * 50)
    assert collection.name == "x" * 50 and collection.description == "Course prompts"
    assert CollectionService.create(user, "A").description is None


def test_create_reports_invalid_name_and_description(make_user):
    user = make_user()
    with pytest.raises(ValidationError) as exc:
        CollectionService.create(user, "   ", "x" * 256)
    assert set(exc.value.errors) == {"name", "description"}
    assert user.collections.count() == 1


def test_collection_limit_counts_favorites_and_applies_per_user(make_user):
    user = make_user()
    other = make_user()
    for index in range(19):
        CollectionService.create(user, f"Collection {index}")
    assert user.collections.count() == 20

    with pytest.raises(ValidationError) as exc:
        CollectionService.create(user, "One too many")
    assert "up to 20" in exc.value.errors["collection"]
    assert user.collections.count() == 20
    assert CollectionService.create(other, "Another user's collection").user_id == other.id

    CollectionService.delete(user.collections.filter_by(name="Collection 0").one())
    assert CollectionService.create(user, "Replacement").user_id == user.id
    assert user.collections.count() == 20


def test_service_protects_favorites_from_rename_and_delete(make_user):
    user = make_user()
    favorites = user.collections.filter_by(is_default=True).one()
    with pytest.raises(ValidationError):
        CollectionService.rename(favorites, "Renamed")
    with pytest.raises(ValidationError):
        CollectionService.delete(favorites)
    assert favorites.name == "Favorites" and user.collections.count() == 1
