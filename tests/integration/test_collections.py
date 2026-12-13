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


def test_add_from_details_and_remove_from_one_collection(client, db, make_user):
    author = make_user("bob")
    reader = make_user("alice")
    private_collection = CollectionService.create(author, "Private collection")
    collection = CollectionService.create(reader, "Research")
    favorites = reader.collections.filter_by(is_default=True).one()
    prompt = Prompt(owner=author, status=PromptStatus.PUBLISHED, title="A helpful prompt")
    db.session.add(prompt)
    db.session.commit()
    details_url = f"/prompts/{prompt.id}"
    add_url = f"/collections{details_url}/add"
    collection_url = f"/collections/{collection.id}"
    remove_url = f"{collection_url}{details_url}/remove"

    assert "Add to Collection" not in client.get(details_url).get_data(as_text=True)
    sign_in(client, "alice")
    page = client.get(details_url).get_data(as_text=True)
    assert f'action="{add_url}"' in page
    assert f'<option value="{favorites.id}">Favorites</option>' in page
    assert f'<option value="{collection.id}">Research</option>' in page
    assert private_collection.name not in page

    added = client.post(add_url, data={"collection_id": collection.id}, follow_redirects=True)
    assert "Prompt added to collection." in added.get_data(as_text=True)
    page = client.get(collection_url).get_data(as_text=True)
    assert f'href="{details_url}">A helpful prompt</a>' in page
    assert f'action="{remove_url}"' in page

    duplicate = client.post(add_url, data={"collection_id": collection.id}, follow_redirects=True)
    assert "This prompt is already in that collection." in duplicate.get_data(as_text=True)
    assert collection.prompts.count() == 1
    assert client.post(add_url, data={"collection_id": favorites.id}).status_code == 302

    removed = client.post(remove_url, follow_redirects=True)
    assert "Prompt removed from collection." in removed.get_data(as_text=True)
    assert collection.prompts.count() == 0
    assert favorites.prompts.one().id == prompt.id
    assert db.session.get(Prompt, prompt.id).status == PromptStatus.PUBLISHED
    repeated = client.post(remove_url, follow_redirects=True)
    assert "This prompt is no longer in that collection." in repeated.get_data(as_text=True)


def test_archive_keeps_the_link_and_restore_shows_the_saved_prompt_again(client, app, db, make_user):
    author = make_user("bob")
    reader = make_user("alice")
    favorites = reader.collections.filter_by(is_default=True).one()
    prompt = Prompt(owner=author, status=PromptStatus.PUBLISHED, title="A helpful prompt")
    db.session.add(prompt)
    db.session.commit()
    details_url = f"/prompts/{prompt.id}"
    favorites_url = f"/collections/{favorites.id}"
    sign_in(client, "alice")
    assert client.post(f"/collections{details_url}/add", data={"collection_id": favorites.id}).status_code == 302

    owner_client = app.test_client()
    sign_in(owner_client, "bob")
    assert owner_client.post(f"{details_url}/archive").status_code == 302
    page = client.get(favorites_url).get_data(as_text=True)
    assert "Prompt no longer available" in page
    assert "A helpful prompt" not in page and f'href="{details_url}"' not in page
    assert favorites.prompts.one().id == prompt.id

    assert owner_client.post(f"{details_url}/restore").status_code == 302
    page = client.get(favorites_url).get_data(as_text=True)
    assert f'href="{details_url}">A helpful prompt</a>' in page

    assert owner_client.post(f"{details_url}/archive").status_code == 302
    assert client.post(f"{favorites_url}{details_url}/remove").status_code == 302
    assert favorites.prompts.count() == 0 and prompt.status == PromptStatus.ARCHIVED


def test_membership_routes_enforce_sign_in_ownership_publication_and_csrf(client, app, db, make_user, monkeypatch):
    reader = make_user("alice")
    author = make_user("bob")
    favorites = reader.collections.filter_by(is_default=True).one()
    other_favorites = author.collections.filter_by(is_default=True).one()
    published = Prompt(owner=author, status=PromptStatus.PUBLISHED, title="Public prompt")
    draft = Prompt(owner=reader, status=PromptStatus.DRAFT, title="Private draft")
    db.session.add_all([published, draft])
    db.session.commit()
    add_url = f"/collections/prompts/{published.id}/add"
    draft_url = f"/collections/prompts/{draft.id}/add"
    remove_url = f"/collections/{favorites.id}/prompts/{published.id}/remove"
    assert client.post(add_url, data={"collection_id": favorites.id}).status_code == 401
    assert client.post(remove_url).status_code == 401
    sign_in(client, "alice")
    assert client.get(add_url).status_code == 405 and client.get(remove_url).status_code == 405
    assert client.post(add_url, data={"collection_id": "99999999999999"}).status_code == 400
    assert client.post(add_url, data={"collection_id": other_favorites.id}).status_code == 403
    assert client.post(f"/collections/{other_favorites.id}/prompts/{published.id}/remove").status_code == 403
    assert client.post(draft_url, data={"collection_id": favorites.id}).status_code == 404
    assert "Add to Collection" not in client.get(f"/prompts/{draft.id}").get_data(as_text=True)

    monkeypatch.setitem(app.config, "WTF_CSRF_ENABLED", True)
    assert client.post(add_url, data={"collection_id": favorites.id}).status_code == 400
    assert client.post(remove_url).status_code == 400
    assert favorites.prompts.count() == 0 and other_favorites.prompts.count() == 0
