"""Publishing and public/owner prompt detail flows (FR-07, FR-11; Design Figures 6 and 7)."""
import pytest
from sqlalchemy import update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm.attributes import set_committed_value

from app.models import Prompt, PromptVariable, PromptVersion, Rating, Review, Tag
from app.models.enums import PromptStatus, ReviewStatus, TagCategory
from app.services.errors import ValidationError
from app.services.prompt_service import PromptService
from app.services.version_service import VersionService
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


def test_drafts_tab_has_publish_buttons_only_for_own_drafts(client, db, make_user):
    alice = make_user("alice")
    bob = make_user("bob")
    alice_draft, _ = _draft(db, alice, title="Alice saved prompt")
    bob_draft, _ = _draft(db, bob, title="Bob private prompt")
    sign_in(client, "alice")

    page = client.get("/my-prompts?tab=drafts").get_data(as_text=True)

    assert "Alice saved prompt" in page
    assert "Bob private prompt" not in page
    assert f'action="/prompts/{alice_draft.id}/publish"' in page
    assert f"/prompts/{bob_draft.id}/publish" not in page


def test_separate_my_drafts_page_and_nav_link_are_gone(client, db, make_user):
    make_user("alice")
    sign_in(client, "alice")

    assert client.get("/prompts/drafts").status_code == 404
    assert "My drafts" not in client.get("/my-prompts").get_data(as_text=True)


def test_publish_from_editor_saves_the_open_form_first(client, db, make_user):
    owner = make_user("alice")
    tag = _tag(db)
    prompt, _ = _draft(db, owner, title="Old title")
    sign_in(client, "alice")

    response = client.post(f"/prompts/{prompt.id}/publish", data={
        "title": "Edited title",
        "description": "A useful summary",
        "target_model": "GPT",
        "template_body": "Summarize {{topic}}",
        "tag_ids": [str(tag.id)],
        "variables[topic][label]": "Topic",
        "variables[topic][data_type]": "Text",
    })

    assert response.status_code == 302
    assert response.headers["Location"].endswith(f"/prompts/{prompt.id}")
    published = db.session.get(Prompt, prompt.id)
    assert published.title == "Edited title"
    assert published.status == PromptStatus.PUBLISHED


def test_failed_publish_shows_the_editor_with_all_problems(client, db, make_user):
    owner = make_user("alice")
    prompt, _ = _draft(db, owner)
    sign_in(client, "alice")

    response = client.post(f"/prompts/{prompt.id}/publish")
    page = response.get_data(as_text=True)

    assert response.status_code == 400
    assert "Fix these problems" in page
    assert "Add at least one tag." in page
    # Save Draft in that editor must save, not publish again.
    assert f'action="/prompts/{prompt.id}/edit"' in page
    assert db.session.get(Prompt, prompt.id).status == PromptStatus.DRAFT


def test_editor_publish_with_unsaveable_fields_lists_every_problem(client, db, make_user):
    owner = make_user("alice")
    prompt, _ = _draft(db, owner)
    sign_in(client, "alice")

    response = client.post(f"/prompts/{prompt.id}/publish", data={
        "title": "bad", "description": "", "target_model": "GPT",
        "template_body": "Summarize {{topic}}", "variables[topic][label]": "Topic",
    })
    page = response.get_data(as_text=True)

    assert response.status_code == 400
    for message in ("Enter a title between 5 and 100 characters.", "Enter a description.",
                    "Add at least one tag."):
        assert message in page
    assert db.session.get(Prompt, prompt.id).status == PromptStatus.DRAFT


def test_new_prompt_editor_has_no_publish_button(client, db, make_user):
    make_user("alice")
    sign_in(client, "alice")

    page = client.get("/prompts/new").get_data(as_text=True)

    assert "Save Draft" in page
    assert "/publish" not in page


def test_publish_rejects_huge_prompt_ids_with_404(client, db, make_user):
    make_user("alice")
    sign_in(client, "alice")

    assert client.post("/prompts/99999999999/publish").status_code == 404
    assert client.get("/prompts/99999999999").status_code == 404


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

    locked = PromptService.get_prompt(prompt.id, for_update=True)
    with pytest.raises(ValidationError) as error:
        VersionService.validate_for_publish(locked)
    assert "description" in error.value.errors
    assert db.session.get(Prompt, prompt.id).status == PromptStatus.DRAFT


def _publishable_draft(db, owner):
    tag = _tag(db)
    prompt, version = _draft(db, owner)
    version.variables.append(PromptVariable(name="topic", label="Topic"))
    prompt.tags.append(tag)
    db.session.commit()
    return prompt


def _publish_elsewhere(db, prompt):
    """Another request publishes the row; the copy this request loaded earlier still says Draft."""
    db.session.execute(
        update(Prompt).where(Prompt.id == prompt.id)
        .values(status=PromptStatus.PUBLISHED).execution_options(synchronize_session=False)
    )
    db.session.commit()
    set_committed_value(prompt, "status", PromptStatus.DRAFT)


def test_editor_save_draft_is_the_default_submit_button(client, db, make_user):
    owner = make_user("alice")
    prompt, _ = _draft(db, owner)
    sign_in(client, "alice")

    page = client.get(f"/prompts/{prompt.id}/edit").get_data(as_text=True)

    # Pressing Enter submits with the first submit button, which must save and not publish.
    save_at = page.index(">Save Draft</button>")
    publish_at = page.index(f'formaction="/prompts/{prompt.id}/publish"')
    assert save_at < publish_at


def test_publish_database_error_shows_editor_with_503_and_keeps_draft(client, db, make_user, monkeypatch):
    owner = make_user("alice")
    prompt = _publishable_draft(db, owner)
    sign_in(client, "alice")

    def failing_validation(_prompt):
        raise OperationalError("SELECT 1", {}, Exception("database unavailable"))

    monkeypatch.setattr(VersionService, "validate_for_publish", failing_validation)
    response = client.post(f"/prompts/{prompt.id}/publish")

    assert response.status_code == 503
    assert "Publishing could not be completed. Try again." in response.get_data(as_text=True)
    assert db.session.get(Prompt, prompt.id).status == PromptStatus.DRAFT


def test_publish_after_another_request_published_redirects_to_details(client, db, make_user, monkeypatch):
    owner = make_user("alice")
    prompt = _publishable_draft(db, owner)
    sign_in(client, "alice")
    validate = VersionService.validate_for_publish

    def published_meanwhile(locked):
        validate(locked)
        _publish_elsewhere(db, locked)

    monkeypatch.setattr(VersionService, "validate_for_publish", published_meanwhile)
    response = client.post(f"/prompts/{prompt.id}/publish", follow_redirects=True)

    assert response.status_code == 200
    assert response.request.path == f"/prompts/{prompt.id}"
    assert "This prompt is no longer a draft. Reload the page." in response.get_data(as_text=True)


def test_lock_draft_returns_none_for_another_owner_or_a_non_draft(db, make_user):
    owner = make_user("alice")
    other = make_user("bob")
    draft, _ = _draft(db, owner)
    published, _ = _draft(db, owner, status=PromptStatus.PUBLISHED)

    assert PromptService.lock_draft(draft.id, owner).id == draft.id
    assert PromptService.lock_draft(draft.id, other) is None
    assert PromptService.lock_draft(published.id, owner) is None
    assert PromptService.lock_draft(999, owner) is None


def test_lock_draft_reads_the_status_again_instead_of_the_stale_copy(db, make_user):
    owner = make_user("alice")
    prompt, _ = _draft(db, owner)
    _publish_elsewhere(db, prompt)

    assert PromptService.lock_draft(prompt.id, owner) is None


def test_publish_save_database_error_shows_editor_with_503(client, db, make_user, monkeypatch):
    owner = make_user("alice")
    prompt = _publishable_draft(db, owner)
    sign_in(client, "alice")

    def failing_save(_draft, **_values):
        raise OperationalError("UPDATE prompts", {}, Exception("database unavailable"))

    monkeypatch.setattr(PromptService, "update_draft", staticmethod(failing_save))
    response = client.post(f"/prompts/{prompt.id}/publish", data={
        "title": "Summarize an article", "template_body": "Summarize {{topic}}",
    })

    assert response.status_code == 503
    assert "Publishing could not be completed. Try again." in response.get_data(as_text=True)
    assert db.session.get(Prompt, prompt.id).status == PromptStatus.DRAFT


def test_saving_a_draft_that_was_published_meanwhile_changes_nothing(db, make_user):
    owner = make_user("alice")
    prompt, _ = _draft(db, owner)
    _publish_elsewhere(db, prompt)

    with pytest.raises(ValidationError) as error:
        PromptService.update_draft(prompt, title="Changed after publishing",
                                   template_body="Summarize {{topic}}")

    assert error.value.errors == {"status": "This prompt is no longer a draft. Reload the page."}
    db.session.expire_all()
    saved = db.session.get(Prompt, prompt.id)
    assert saved.status == PromptStatus.PUBLISHED
    assert saved.title == "Summarize an article"


def test_editor_save_after_publish_elsewhere_redirects_to_details(client, db, make_user, monkeypatch):
    owner = make_user("alice")
    prompt, _ = _draft(db, owner)
    sign_in(client, "alice")
    update_draft = PromptService.update_draft

    def published_meanwhile(draft, **values):
        _publish_elsewhere(db, draft)
        return update_draft(draft, **values)

    monkeypatch.setattr(PromptService, "update_draft", staticmethod(published_meanwhile))
    response = client.post(f"/prompts/{prompt.id}/edit", data={
        "title": "Changed after publishing", "template_body": "Summarize {{topic}}",
        "variables[topic][label]": "Topic",
    })

    assert response.status_code == 302
    assert response.headers["Location"].endswith(f"/prompts/{prompt.id}")
    db.session.expire_all()
    assert db.session.get(Prompt, prompt.id).title == "Summarize an article"


def test_missing_and_hidden_prompts_get_the_same_404_page(client, db, make_user):
    owner = make_user("alice")
    hidden, _ = _draft(db, owner, status=PromptStatus.HIDDEN)

    missing = client.get("/prompts/987654")
    unavailable = client.get(f"/prompts/{hidden.id}")

    assert missing.status_code == unavailable.status_code == 404
    assert missing.get_data(as_text=True) == unavailable.get_data(as_text=True)
    assert "Prompt not available" in missing.get_data(as_text=True)


def test_publish_of_an_already_published_prompt_is_refused(db, make_user):
    owner = make_user("alice")
    prompt, _ = _draft(db, owner, status=PromptStatus.PUBLISHED)

    with pytest.raises(ValidationError) as error:
        PromptService.publish(prompt)
    assert "status" in error.value.errors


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
        assert response.status_code == 404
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


def test_owner_sees_publish_button_on_own_draft_details(client, db, make_user):
    owner = make_user("alice")
    prompt, _ = _draft(db, owner)
    sign_in(client, "alice")

    page = client.get(f"/prompts/{prompt.id}").get_data(as_text=True)

    assert "Status: Draft" in page
    assert f'action="/prompts/{prompt.id}/publish"' in page
    assert "data-workbench" not in page
