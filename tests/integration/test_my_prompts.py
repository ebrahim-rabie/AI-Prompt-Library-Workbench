"""Manage a user's prompts through the dashboard (FR-06, UC-07)."""

import pytest

from app.models import Prompt, PromptVariable, PromptVersion, Tag
from app.models.enums import PromptStatus, TagCategory
from app.services.prompt_service import PromptService
from tests.conftest import sign_in


def test_tabs_show_only_the_owners_prompts_in_that_status(client, db, make_user):
    owner = make_user("alice")
    other = make_user("bob")
    sign_in(client, owner.username)
    db.session.add_all([
        Prompt(owner_id=owner.id, title="Alice's draft", status=PromptStatus.DRAFT),
        Prompt(owner_id=owner.id, title="Alice's published prompt", status=PromptStatus.PUBLISHED),
        Prompt(owner_id=owner.id, title="Alice's archive", status=PromptStatus.ARCHIVED),
        Prompt(owner_id=owner.id, title="Hidden prompt", status=PromptStatus.HIDDEN),
        Prompt(owner_id=other.id, title="Bob's prompt", status=PromptStatus.DRAFT),
    ])
    db.session.commit()

    for tab, title, action in (
        ("drafts", "Alice&#39;s draft", "Edit"),
        ("published", "Alice&#39;s published prompt", "Archive"),
        ("archived", "Alice&#39;s archive", "Restore"),
    ):
        url = "/my-prompts" if tab == "drafts" else f"/my-prompts?tab={tab}"
        response = client.get(url)
        page = response.get_data(as_text=True)
        assert response.status_code == 200
        assert f"<h2>{title}</h2>" in page
        assert f'aria-label="{action} {title}"' in page
        assert 'href="/prompts/new"' in page
        assert page.count("<h2>") == 1

    assert client.get("/my-prompts?tab=hidden").status_code == 404


def test_owner_can_reopen_and_delete_a_draft_after_confirmation(client, db, make_user):
    owner = make_user("alice")
    sign_in(client, owner.username)
    tag = Tag(name="Writing", category=TagCategory.DOMAIN)
    db.session.add(tag)
    db.session.commit()
    draft = PromptService.create_draft(owner, title="Draft to remove", template_body="{{topic}}", tag_ids=[tag.id])
    draft_id = draft.id
    version_id = draft.latest_version().id
    variable_id = draft.latest_version().variables[0].id
    tag_id = tag.id
    edit_url = f"/prompts/{draft_id}/edit"
    delete_url = f"/prompts/{draft_id}/delete"

    listing = client.get("/my-prompts").get_data(as_text=True)
    assert f'href="{edit_url}"' in listing and f'href="{delete_url}"' in listing
    assert 'value="Draft to remove"' in client.get(edit_url).get_data(as_text=True)
    confirmation = client.get(delete_url).get_data(as_text=True)
    assert "Draft to remove" in confirmation and 'name="confirm" value="yes"' in confirmation

    assert client.post(delete_url).status_code == 400
    assert db.session.get(Prompt, draft_id) is not None
    deleted = client.post(delete_url, data={"confirm": "yes"}, follow_redirects=True)
    assert "Draft deleted." in deleted.get_data(as_text=True)
    assert "No drafts yet." in deleted.get_data(as_text=True)
    assert db.session.get(Prompt, draft_id) is None
    assert db.session.get(PromptVersion, version_id) is None
    assert db.session.get(PromptVariable, variable_id) is None
    assert db.session.get(Tag, tag_id) is not None


def test_archive_and_restore_keep_forks_collections_and_versions(client, db, make_user):
    owner = make_user("alice")
    reader = make_user("bob")
    sign_in(client, owner.username)
    prompt = PromptService.create_draft(owner, title="Shareable prompt", template_body="{{topic}}")
    prompt.status = PromptStatus.PUBLISHED
    fork = Prompt(owner_id=reader.id, title="A fork", original=prompt)
    db.session.add(fork)
    favorites, = reader.collections
    favorites.prompts.append(prompt)
    db.session.commit()
    prompt_id = prompt.id
    version_id = prompt.latest_version().id

    archive_url = f"/prompts/{prompt_id}/archive"
    assert client.get(archive_url).status_code == 405
    archived = client.post(archive_url, follow_redirects=True)
    assert archived.request.args.get("tab") == "archived"
    assert "Prompt archived." in archived.get_data(as_text=True)
    assert "Shareable prompt" not in client.get("/my-prompts?tab=published").get_data(as_text=True)
    assert prompt.status == PromptStatus.ARCHIVED
    assert fork.original_prompt_id == prompt_id
    assert favorites.prompts.one().id == prompt_id
    assert prompt.latest_version().id == version_id

    restored = client.post(f"/prompts/{prompt_id}/restore", follow_redirects=True)
    assert restored.request.args.get("tab") == "published"
    assert "Prompt restored." in restored.get_data(as_text=True)
    assert "Shareable prompt" in restored.get_data(as_text=True)
    assert prompt.status == PromptStatus.PUBLISHED
    assert fork.original_prompt_id == prompt_id
    assert favorites.prompts.one().id == prompt_id


@pytest.mark.parametrize("status, action", [
    (PromptStatus.DRAFT, "archive"),
    (PromptStatus.PUBLISHED, "restore"),
    (PromptStatus.ARCHIVED, "archive"),
    (PromptStatus.HIDDEN, "restore"),
])
def test_wrong_status_cannot_be_changed(client, db, make_user, status, action):
    owner = make_user("alice")
    sign_in(client, owner.username)
    prompt = Prompt(owner_id=owner.id, title="Status to keep", status=status)
    db.session.add(prompt)
    db.session.commit()

    response = client.post(f"/prompts/{prompt.id}/{action}", follow_redirects=True)
    assert "This action requires" in response.get_data(as_text=True)
    assert prompt.status == status


def test_prompt_actions_require_sign_in_ownership_and_csrf(client, app, db, make_user, monkeypatch):
    owner = make_user("alice")
    other = make_user("bob")
    draft = Prompt(owner_id=owner.id, title="Private draft", status=PromptStatus.DRAFT)
    published = Prompt(owner_id=owner.id, title="Published prompt", status=PromptStatus.PUBLISHED)
    db.session.add_all([draft, published])
    db.session.commit()
    delete_url = f"/prompts/{draft.id}/delete"
    archive_url = f"/prompts/{published.id}/archive"

    assert client.get("/my-prompts").status_code == 401
    assert client.post(archive_url).status_code == 401
    sign_in(client, other.username)
    assert client.get(delete_url).status_code == 403
    assert client.post(delete_url, data={"confirm": "yes"}).status_code == 403
    assert client.post(archive_url).status_code == 403

    client.post("/logout")
    sign_in(client, owner.username)
    assert client.post(f"/prompts/{published.id}/delete", data={"confirm": "yes"}).status_code == 404
    monkeypatch.setitem(app.config, "WTF_CSRF_ENABLED", True)
    assert client.post(delete_url, data={"confirm": "yes"}).status_code == 400
    assert client.post(archive_url).status_code == 400
    assert db.session.get(Prompt, draft.id) is not None
    assert published.status == PromptStatus.PUBLISHED
