"""Publishing and public/owner prompt detail flows (FR-07, FR-11)."""
import pytest
from sqlalchemy import update

from app.models import Prompt, PromptVariable, PromptVersion, Rating, Review, Tag
from app.models.enums import PromptStatus, ReviewStatus, TagCategory
from app.services.errors import ValidationError
from app.services.prompt_publish_service import PromptPublishService
from tests.conftest import sign_in


def _draft(db, owner, *, status=PromptStatus.DRAFT, title="Summarize an article",
           description="A useful summary", target_model="GPT", body="Summarize {{topic}}"):
    prompt = Prompt(owner=owner, status=status, title=title, description=description,
                    target_model=target_model)
    version = PromptVersion(version_number=1, template_body=body)
    prompt.versions.append(version)
    db.session.add(prompt)
    db.session.commit()
    return prompt, version


def _tag(db, name="Writing"):
    tag = Tag(name=name, category=TagCategory.TASK)
    db.session.add(tag)
    db.session.commit()
    return tag


def test_publish_finalizes_saved_version_one_and_redirects(client, db, make_user):
    owner = make_user("alice")
    tag = _tag(db)
    prompt, version = _draft(db, owner)
    variable = PromptVariable(name="topic", label="Subject", data_type="LongText",
                              default_value="climate", is_required=True)
    version.variables.append(variable)
    prompt.tags.append(tag)
    db.session.commit()
    sign_in(client, "alice")

    response = client.post(f"/prompts/{prompt.id}/publish")

    assert response.status_code == 302
    assert response.headers["Location"].endswith(f"/prompts/{prompt.id}")
    assert prompt.status == PromptStatus.PUBLISHED
    assert len(prompt.versions) == 1 and prompt.latest_version().id == version.id
    assert prompt.latest_version().variables[0].label == "Subject"
    assert prompt.latest_version().variables[0].data_type == "LongText"
    assert prompt.latest_version().variables[0].default_value == "climate"
    assert prompt.latest_version().variables[0].is_required is True
    assert client.post(f"/prompts/{prompt.id}/publish").status_code == 404
    assert len(prompt.versions) == 1


def test_publish_lists_all_validation_problems_and_keeps_draft(client, db, make_user):
    owner = make_user("alice")
    prompt, _ = _draft(db, owner, title="bad", description=" ", target_model=None, body=" ")
    sign_in(client, "alice")

    response = client.post(f"/prompts/{prompt.id}/publish")
    page = response.get_data(as_text=True)

    assert response.status_code == 400
    assert "Enter a title between 5 and 100 characters." in page
    assert "Enter a description." in page
    assert "Choose a target model." in page
    assert "Add at least one tag." in page
    assert "Enter a non-empty template." in page
    assert prompt.status == PromptStatus.DRAFT
    assert len(prompt.versions) == 1


def test_publish_checks_placeholder_variable_mapping(client, db, make_user):
    owner = make_user("alice")
    tag = _tag(db)
    prompt, version = _draft(db, owner, body="Write {{topic}} for {{audience}}")
    prompt.tags.append(tag)
    version.variables.append(PromptVariable(name="unused", label="Unused"))
    db.session.commit()
    sign_in(client, "alice")

    response = client.post(f"/prompts/{prompt.id}/publish")
    page = response.get_data(as_text=True)

    assert response.status_code == 400
    assert "Add a variable for each placeholder: audience, topic." in page
    assert "Remove variables that are not used: unused." in page
    assert prompt.status == PromptStatus.DRAFT


def test_publish_reports_variable_limit_and_mismatch_together(client, db, make_user):
    owner = make_user("alice")
    prompt, version = _draft(db, owner)
    tag = _tag(db)
    prompt.tags.append(tag)
    version.variables.extend([
        PromptVariable(name=f"extra_{number}", label=f"Extra {number}")
        for number in range(11)
    ])
    db.session.commit()
    sign_in(client, "alice")

    page = client.post(f"/prompts/{prompt.id}/publish").get_data(as_text=True)
    assert "Define no more than 10 variables." in page
    assert "Add a variable for each placeholder: topic." in page
    assert "Remove variables that are not used:" in page


def test_my_drafts_lists_only_the_signed_in_owners_drafts(client, db, make_user):
    alice = make_user("alice")
    bob = make_user("bob")
    alice_draft, _ = _draft(db, alice, title="Alice saved prompt")
    bob_draft, _ = _draft(db, bob, title="Bob private prompt")
    sign_in(client, "alice")

    response = client.get("/prompts/drafts")
    page = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "Alice saved prompt" in page
    assert "Bob private prompt" not in page
    assert f"/prompts/{alice_draft.id}/publish" in page
    assert f"/prompts/{bob_draft.id}/publish" not in page


def test_publish_post_requires_csrf_when_protection_is_enabled(app, client, db, make_user):
    owner = make_user("alice")
    prompt, _ = _draft(db, owner)
    sign_in(client, "alice")
    app.config["WTF_CSRF_ENABLED"] = True

    response = client.post(f"/prompts/{prompt.id}/publish")
    assert response.status_code == 400
    assert prompt.status == PromptStatus.DRAFT


def test_publish_requires_owner_and_login(client, db, make_user):
    owner = make_user("alice")
    other = make_user("bob")
    prompt, _ = _draft(db, owner)
    assert client.post(f"/prompts/{prompt.id}/publish").status_code == 401
    sign_in(client, "bob")
    assert client.post(f"/prompts/{prompt.id}/publish").status_code == 403


def test_publish_refreshes_preloaded_prompt_before_validating(db, make_user):
    owner = make_user("alice")
    tag = _tag(db)
    prompt, _ = _draft(db, owner)
    prompt.tags.append(tag)
    db.session.commit()
    db.session.execute(
        update(Prompt).where(Prompt.id == prompt.id)
        .values(description=" ").execution_options(synchronize_session=False)
    )

    with pytest.raises(ValidationError) as error:
        PromptPublishService.publish(prompt.id, owner.id)
    assert "description" in error.value.errors
    assert db.session.get(Prompt, prompt.id).status == PromptStatus.DRAFT


def test_published_details_show_prompt_metadata_and_only_visible_reviews(client, db, make_user):
    owner = make_user("alice", display_name="Alice Author")
    reviewer = make_user("bob", display_name="Bob Reviewer")
    prompt, _ = _draft(db, owner, status=PromptStatus.PUBLISHED)
    version = PromptVersion(version_number=2, template_body="Summarize {{latest_topic}}")
    prompt.versions.append(version)
    prompt.average_rating = 4.5
    prompt.fork_count = 3
    tag = _tag(db)
    prompt.tags.append(tag)
    version.variables.append(PromptVariable(name="latest_topic", label="Latest subject", data_type="Text"))
    db.session.add_all([
        Rating(user=reviewer, prompt=prompt, value=5),
        Review(user=reviewer, prompt=prompt, comment="Helpful prompt", status=ReviewStatus.VISIBLE),
        Review(user=owner, prompt=prompt, comment="Hidden content", status=ReviewStatus.HIDDEN),
    ])
    db.session.commit()

    response = client.get(f"/prompts/{prompt.id}")
    page = response.get_data(as_text=True)

    assert response.status_code == 200
    for content in ("Summarize an article", "Alice Author", "A useful summary", "Writing",
                    "GPT", "Summarize {{latest_topic}}", "Latest subject", "4.5 / 5 (1 rating)",
                    "3", "Helpful prompt"):
        assert content in page
    assert "Hidden content" not in page


def test_hidden_or_archived_details_do_not_leak_to_non_owner(client, db, make_user):
    owner = make_user("alice")
    for status in (PromptStatus.HIDDEN, PromptStatus.ARCHIVED):
        prompt, _ = _draft(db, owner, status=status)
        response = client.get(f"/prompts/{prompt.id}")
        page = response.get_data(as_text=True)
        assert response.status_code == 200
        assert "Prompt not available" in page
        assert "Summarize an article" not in page
        assert "A useful summary" not in page
        if status == PromptStatus.HIDDEN:
            hidden_prompt = prompt

    sign_in(client, "alice")
    owner_page = client.get(f"/prompts/{hidden_prompt.id}").get_data(as_text=True)
    assert "Summarize an article" in owner_page
    assert "Status: Hidden" in owner_page


def test_fork_details_link_uses_generic_original_label(client, db, make_user):
    owner = make_user("alice")
    original, _ = _draft(db, owner, status=PromptStatus.HIDDEN, title="Original private title")
    fork, _ = _draft(db, owner, status=PromptStatus.PUBLISHED, title="My fork")
    fork.original = original
    db.session.commit()

    page = client.get(f"/prompts/{fork.id}").get_data(as_text=True)
    assert "View original prompt" in page
    assert "Original private title" not in page
