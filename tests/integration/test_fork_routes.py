"""Integration tests for FR-14 Fork Prompt routes and UI (UC-13)."""
from app.models import Prompt, PromptVariable, PromptVersion, Tag
from app.models.enums import PromptStatus, TagCategory, TargetModel, VarType
from tests.conftest import sign_in


def _make_published(db, owner, title="Summarizer prompt"):
    tag = Tag(name="Summarization", category=TagCategory.TASK)
    db.session.add(tag)
    db.session.flush()
    prompt = Prompt(
        owner_id=owner.id,
        title=title,
        description="Summarize an article",
        target_model=TargetModel.GPT,
        status=PromptStatus.PUBLISHED,
        tags=[tag],
    )
    version = PromptVersion(version_number=1, template_body="Summarize {{article}} in {{lines}} lines.")
    version.variables.extend([
        PromptVariable(name="article", label="Article", data_type=VarType.LONG_TEXT, is_required=True),
        PromptVariable(name="lines", label="Lines", data_type=VarType.NUMBER, default_value="3", is_required=False),
    ])
    prompt.versions.append(version)
    db.session.add(prompt)
    db.session.commit()
    return prompt


def test_fork_button_visibility_on_details_page(client, db, make_user):
    author = make_user("visauthor")
    viewer = make_user("visviewer")
    prompt = _make_published(db, author)

    # Guest does not see the Fork button.
    guest_page = client.get(f"/prompts/{prompt.id}").get_data(as_text=True)
    assert f"/prompts/{prompt.id}/fork" not in guest_page

    # Owner does not see the Fork button (UC-13 1a).
    sign_in(client, "visauthor")
    owner_page = client.get(f"/prompts/{prompt.id}").get_data(as_text=True)
    assert f"/prompts/{prompt.id}/fork" not in owner_page
    client.post("/logout")

    # Signed-in non-owner sees the Fork button.
    sign_in(client, "visviewer")
    viewer_page = client.get(f"/prompts/{prompt.id}").get_data(as_text=True)
    assert f'action="/prompts/{prompt.id}/fork"' in viewer_page
    assert "Fork prompt" in viewer_page


def test_signed_in_non_owner_can_fork_edit_and_publish(client, db, make_user):
    author = make_user("origauthor")
    make_user("forkmember")
    original = _make_published(db, author)

    sign_in(client, "forkmember")
    response = client.post(f"/prompts/{original.id}/fork")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/edit")

    fork_id = int(response.headers["Location"].split("/prompts/")[1].split("/")[0])
    forked = db.session.get(Prompt, fork_id)
    db.session.refresh(original)
    assert original.fork_count == 1
    assert forked.status == PromptStatus.DRAFT
    assert forked.original_prompt_id == original.id

    # Editor opens with the copied template and variables.
    editor_page = client.get(f"/prompts/{fork_id}/edit").get_data(as_text=True)
    assert "Summarizer prompt" in editor_page
    assert "Summarize {{article}} in {{lines}} lines." in editor_page

    # Publishing the fork keeps the link back to the original prompt.
    pub = client.post(f"/prompts/{fork_id}/publish", follow_redirects=True)
    assert pub.status_code == 200
    detail_html = pub.get_data(as_text=True)
    assert f'href="/prompts/{original.id}">View original prompt</a>' in detail_html


def test_guest_gets_401_and_owner_gets_403_on_fork_post(client, db, make_user):
    author = make_user("authauthor")
    prompt = _make_published(db, author)

    assert client.post(f"/prompts/{prompt.id}/fork").status_code == 401

    sign_in(client, "authauthor")
    assert client.post(f"/prompts/{prompt.id}/fork").status_code == 403
    db.session.refresh(prompt)
    assert prompt.fork_count == 0


def test_fork_unavailable_prompt_shows_404_error(client, db, make_user):
    author = make_user("archauthor")
    make_user("archforker")
    archived = Prompt(
        owner_id=author.id,
        title="Archived prompt",
        status=PromptStatus.ARCHIVED,
    )
    archived.versions.append(PromptVersion(version_number=1, template_body="Hello"))
    db.session.add(archived)
    db.session.commit()

    sign_in(client, "archforker")
    response = client.post(f"/prompts/{archived.id}/fork")
    assert response.status_code == 404
    assert "Prompt not available" in response.get_data(as_text=True)
