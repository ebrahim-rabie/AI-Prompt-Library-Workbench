"""Collection management through Flask routes (FR-15, UC-14)."""

from app.models import Collection, Prompt, collection_prompts
from app.models.enums import PromptStatus
from app.services.collection_service import CollectionService
from tests.conftest import sign_in


def test_owner_can_create_rename_and_delete_a_collection(client, db, make_user):
    owner = make_user("alice")
    other = make_user("bob")
    CollectionService.create(other, "Bobs private collection")
    sign_in(client, "alice")
    index = client.get("/collections").get_data(as_text=True)
    assert "Favorites" in index and "New collection" in index
    assert "Bobs private collection" not in index

    created = client.post("/collections", data={"name": "Research", "description": "Paper prompts"})
    assert created.status_code == 302
    collection = owner.collections.filter_by(name="Research").one()
    collection_id = collection.id
    detail_url = f"/collections/{collection_id}"
    assert created.headers["Location"] == detail_url
    detail = client.get(detail_url).get_data(as_text=True)
    assert "Research" in detail and "Paper prompts" in detail and "0 saved prompts" in detail

    rename_url = f"{detail_url}/rename"
    assert client.post(rename_url, data={"name": "Study"}).status_code == 400
    assert collection.name == "Research"
    invalid = client.post(rename_url, data={"name": "x" * 51, "confirm": "yes"})
    assert invalid.status_code == 400
    assert "Enter a name between 1 and 50 characters." in invalid.get_data(as_text=True)
    renamed = client.post(rename_url, data={"name": "Study", "confirm": "yes"})
    assert renamed.status_code == 302 and collection.name == "Study"

    prompt = Prompt(owner=owner, status=PromptStatus.PUBLISHED, title="A saved prompt")
    db.session.add(prompt)
    collection.prompts.append(prompt)
    db.session.commit()
    prompt_id = prompt.id
    assert "1 saved prompt" in client.get(detail_url).get_data(as_text=True)

    delete_url = f"{detail_url}/delete"
    assert "Delete Collection?" in client.get(delete_url).get_data(as_text=True)
    assert client.post(delete_url).status_code == 400
    deleted = client.post(delete_url, data={"confirm": "yes"}, follow_redirects=True)
    assert "Collection deleted." in deleted.get_data(as_text=True)
    assert db.session.get(Collection, collection_id) is None
    assert db.session.get(Prompt, prompt_id) is not None
    assert db.session.execute(db.select(collection_prompts)).all() == []


def test_create_shows_validation_errors_and_preserves_entered_values(client, make_user):
    owner = make_user("alice")
    sign_in(client, "alice")
    response = client.post("/collections", data={"name": "   ", "description": "x" * 256})
    assert response.status_code == 400
    page = response.get_data(as_text=True)
    assert "Enter a name between 1 and 50 characters." in page
    assert "Keep the description to 255 characters or fewer." in page
    assert "x" * 256 in page and owner.collections.count() == 1


def test_collections_require_sign_in_ownership_and_csrf(client, app, make_user, monkeypatch):
    owner = make_user("alice")
    other = make_user("bob")
    collection = CollectionService.create(owner, "Research")
    url = f"/collections/{collection.id}"
    assert client.get("/collections").status_code == 401
    assert client.get(url).status_code == 401
    sign_in(client, other.username)
    assert client.get(url).status_code == 403
    assert client.post(f"{url}/rename", data={"name": "Changed", "confirm": "yes"}).status_code == 403
    assert client.post(f"{url}/delete", data={"confirm": "yes"}).status_code == 403

    client.post("/logout")
    sign_in(client, owner.username)
    favorites = owner.collections.filter_by(is_default=True).one()
    favorites_url = f"/collections/{favorites.id}"
    page = client.get(favorites_url).get_data(as_text=True)
    assert "Rename collection" not in page and "Delete Collection" not in page
    assert client.post(f"{favorites_url}/rename", data={"name": "Other", "confirm": "yes"}).status_code == 403
    assert client.get(f"{favorites_url}/delete").status_code == 403
    assert client.post(f"{favorites_url}/delete", data={"confirm": "yes"}).status_code == 403

    monkeypatch.setitem(app.config, "WTF_CSRF_ENABLED", True)
    assert client.post("/collections", data={"name": "No token"}).status_code == 400
    assert client.post(f"{url}/rename", data={"name": "No token", "confirm": "yes"}).status_code == 400
    assert client.post(f"{url}/delete", data={"confirm": "yes"}).status_code == 400
    assert collection.name == "Research" and owner.collections.count() == 2
