"""Published edits, version history, rollback and comparison (FR-08, FR-21)."""

from sqlalchemy.exc import SQLAlchemyError

from app.models import Prompt, PromptVariable, PromptVersion, Tag
from app.models.enums import PromptStatus, TagCategory
from tests.conftest import sign_in


def _published_prompt(db, owner):
    tag = Tag(name="Writing", category=TagCategory.TASK)
    prompt = Prompt(owner=owner, status=PromptStatus.PUBLISHED, title="Original prompt",
                    description="A useful summary", target_model="GPT", tags=[tag])
    version = PromptVersion(version_number=1, template_body="Summarize {{topic}}")
    version.variables.append(PromptVariable(name="topic", label="Subject", is_required=True))
    prompt.versions.append(version)
    db.session.add(prompt)
    db.session.commit()
    return prompt


def _edit_form(prompt):
    return {
        "title": "Updated prompt",
        "description": "A more detailed summary",
        "target_model": "Claude",
        "tag_ids": [str(prompt.tags[0].id)],
        "template_body": "Explain {{topic}} for {{audience}}",
        "change_note": "Add an audience",
        "variables[topic][label]": "New subject",
        "variables[topic][data_type]": "LongText",
        "variables[topic][default_value]": "Recursion",
        "variables[topic][is_required]": "1",
    }


def test_published_edit_creates_new_versions_and_preserves_old_variables(client, db, make_user):
    prompt = _published_prompt(db, make_user("alice"))
    original = prompt.latest_version()
    old_variable = original.variables[0]
    sign_in(client, "alice")
    edit_url = f"/prompts/{prompt.id}/versions/new"
    assert f'href="{edit_url}"' in client.get("/my-prompts?tab=published").get_data(as_text=True)
    assert f'href="{edit_url}"' in client.get(f"/prompts/{prompt.id}").get_data(as_text=True)
    editor = client.get(edit_url).get_data(as_text=True)
    assert "Save New Version" in editor and "Summarize {{topic}}" in editor
    assert 'name="change_note"' in editor

    form = _edit_form(prompt)
    response = client.post(edit_url, data=form, follow_redirects=True)
    assert response.status_code == 200
    assert "Version 2 saved." in response.get_data(as_text=True)
    latest = prompt.latest_version()
    assert latest.version_number == 2 and latest.template_body == form["template_body"]
    assert latest.change_note == "Add an audience"
    assert prompt.status == PromptStatus.PUBLISHED and prompt.title == "Updated prompt"
    topic, audience = latest.variables
    assert topic.id != old_variable.id
    assert (topic.label, topic.data_type, topic.default_value, topic.is_required) == (
        "New subject", "LongText", "Recursion", True,
    )
    assert (audience.name, audience.label) == ("audience", "audience")
    assert original.template_body == "Summarize {{topic}}" and old_variable.label == "Subject"

    response = client.post(edit_url, data={**form, "template_body": "One example of {{topic}}",
                                            "change_note": "   "})
    assert response.status_code == 302
    assert [version.version_number for version in prompt.versions] == [1, 2, 3]
    assert prompt.latest_version().change_note is None
    assert [variable.name for variable in prompt.latest_version().variables] == ["topic"]
    assert [variable.name for variable in latest.variables] == ["topic", "audience"]


def test_invalid_published_edit_reports_errors_without_saving(client, db, make_user):
    prompt = _published_prompt(db, make_user("alice"))
    sign_in(client, "alice")
    form = {
        **_edit_form(prompt), "description": "", "tag_ids": ["999999"],
        "template_body": "Explain {{bad name}}", "change_note": "x" * 256,
    }
    response = client.post(f"/prompts/{prompt.id}/versions/new", data=form)
    assert response.status_code == 400
    page = response.get_data(as_text=True)
    assert "Enter a description." in page
    assert "Select tags from the available list." in page
    assert "Use valid placeholder names inside double braces." in page
    assert "Keep the change note to 255 characters or fewer." in page
    assert prompt.title == "Original prompt" and len(prompt.versions) == 1


def test_only_the_owner_of_a_published_prompt_can_save_a_version(client, db, make_user):
    prompt = _published_prompt(db, make_user("alice"))
    edit_url = f"/prompts/{prompt.id}/versions/new"
    assert client.get(edit_url).status_code == 401
    sign_in(client, make_user("bob").username)
    assert client.get(edit_url).status_code == 403
    assert client.post(edit_url, data=_edit_form(prompt)).status_code == 403
    client.post("/logout")
    sign_in(client, "alice")
    prompt.status = PromptStatus.ARCHIVED
    db.session.commit()
    assert client.post(edit_url, data=_edit_form(prompt)).status_code == 404
    assert len(prompt.versions) == 1


def test_history_lists_versions_and_shows_the_selected_content(client, db, make_user):
    prompt = _published_prompt(db, make_user("alice"))
    prompt.latest_version().template_body = "\nSummarize {{topic}}"
    db.session.commit()
    sign_in(client, "alice")
    base = f"/prompts/{prompt.id}"
    assert client.post(f"{base}/versions/new", data=_edit_form(prompt)).status_code == 302
    assert f'href="{base}/versions"' in client.get(base).get_data(as_text=True)
    assert f'href="{base}/versions"' in client.get(f"{base}/versions/new").get_data(as_text=True)

    history = client.get(f"{base}/versions").get_data(as_text=True)
    assert history.index(">Version 2</a>") < history.index(">Version 1</a>")
    assert 'id="selected-version">Version 2</h2>' in history
    assert "Add an audience" in history and "<time datetime=" in history
    assert "Explain {{topic}} for {{audience}}" in history
    assert "Confirm Rollback" not in history

    older = client.get(f"{base}/versions/1").get_data(as_text=True)
    assert 'id="selected-version">Version 1</h2>' in older
    assert '<pre class="prompt-template">\n\nSummarize {{topic}}</pre>' in older
    assert "Subject (Text)" in older
    assert "Required" in older and "Confirm Rollback" in older
    assert "Explain {{topic}} for {{audience}}" not in older
    assert client.get(f"{base}/versions/99").status_code == 404


def test_confirmed_rollback_copies_the_old_snapshot_as_the_next_version(client, db, make_user):
    prompt = _published_prompt(db, make_user("alice"))
    source = prompt.latest_version()
    source.variables[0].data_type = "LongText"
    source.variables[0].default_value = "Original topic"
    db.session.commit()
    sign_in(client, "alice")
    base = f"/prompts/{prompt.id}/versions"
    form = _edit_form(prompt)
    assert client.post(f"{base}/new", data=form).status_code == 302
    assert client.post(f"{base}/new", data={**form, "template_body": "Version three {{topic}}"}).status_code == 302

    assert client.get(f"{base}/1/rollback").status_code == 405
    assert client.post(f"{base}/1/rollback").status_code == 400
    latest_response = client.post(f"{base}/3/rollback", data={"confirm": "yes"}, follow_redirects=True)
    assert "Choose an older version" in latest_response.get_data(as_text=True)
    assert len(prompt.versions) == 3

    response = client.post(f"{base}/1/rollback", data={"confirm": "yes"}, follow_redirects=True)
    assert response.status_code == 200
    assert "Version 1 was copied to version 4." in response.get_data(as_text=True)
    assert [version.version_number for version in prompt.versions] == [1, 2, 3, 4]
    restored = prompt.latest_version()
    assert restored.template_body == source.template_body
    assert restored.change_note == "Rolled back to version 1."
    original, = source.variables
    variable, = restored.variables
    assert variable.id != original.id
    assert (variable.name, variable.label, variable.data_type, variable.default_value, variable.is_required) == (
        "topic", "Subject", "LongText", "Original topic", True,
    )
    assert prompt.versions[1].template_body == form["template_body"]
    assert prompt.versions[2].template_body == "Version three {{topic}}"
    assert prompt.status == PromptStatus.PUBLISHED and prompt.title == "Updated prompt"
    assert "Summarize {{topic}}" in client.get(f"/prompts/{prompt.id}").get_data(as_text=True)


def test_history_and_rollback_require_ownership_and_a_published_prompt(client, db, make_user):
    prompt = _published_prompt(db, make_user("alice"))
    url = f"/prompts/{prompt.id}/versions"
    assert client.get(url).status_code == 401
    assert client.post(f"{url}/1/rollback", data={"confirm": "yes"}).status_code == 401
    sign_in(client, make_user("bob").username)
    assert client.get(url).status_code == 403
    assert client.get(f"{url}/1").status_code == 403
    assert client.post(f"{url}/1/rollback", data={"confirm": "yes"}).status_code == 403

    client.post("/logout")
    sign_in(client, "alice")
    assert client.post(f"{url}/99/rollback", data={"confirm": "yes"}).status_code == 404
    prompt.status = PromptStatus.ARCHIVED
    db.session.commit()
    assert client.get(url).status_code == 404
    assert client.post(f"{url}/1/rollback", data={"confirm": "yes"}).status_code == 404
    assert len(prompt.versions) == 1


def test_failed_rollback_leaves_version_history_intact(client, db, make_user, monkeypatch):
    prompt = _published_prompt(db, make_user("alice"))
    sign_in(client, "alice")
    url = f"/prompts/{prompt.id}/versions"
    assert client.post(f"{url}/new", data=_edit_form(prompt)).status_code == 302
    previous_ids = [version.id for version in prompt.versions]

    def fail_commit():
        db.session.flush()
        raise SQLAlchemyError("simulated rollback save failure")

    monkeypatch.setattr(db.session, "commit", fail_commit)
    assert client.post(f"{url}/1/rollback", data={"confirm": "yes"}).status_code == 503
    assert [version.id for version in prompt.versions] == previous_ids
    assert prompt.latest_version().version_number == 2
    assert prompt.latest_version().template_body == _edit_form(prompt)["template_body"]


def test_owner_compares_saved_versions_without_modifying_them(client, db, make_user):
    prompt = _published_prompt(db, make_user("alice"))
    sign_in(client, "alice")
    base = f"/prompts/{prompt.id}/versions"
    assert "Compare versions" not in client.get(base).get_data(as_text=True)
    assert client.post(f"{base}/new", data=_edit_form(prompt)).status_code == 302
    history = client.get(base).get_data(as_text=True)
    assert f'action="{base}/compare"' in history
    assert 'value="1" selected' in history and 'value="2" selected' in history

    saved = [(v.id, v.template_body) for v in prompt.versions]
    response = client.get(f"{base}/compare?from=1&to=2")
    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert "<del>Summarize</del>" in page and "<ins>Explain</ins>" in page
    assert "{{topic}}</code> · Changed" in page and "{{audience}}</code> · Added" in page
    assert "<mark>Subject</mark>" in page and "<mark>New subject</mark>" in page
    assert "<mark>Long Text</mark>" in page and "<mark>Recursion</mark>" in page
    reverse = client.get(f"{base}/compare?from=2&to=1").get_data(as_text=True)
    assert "{{audience}}</code> · Removed" in reverse
    assert "<del>Explain</del>" in reverse and "<ins>Summarize</ins>" in reverse
    db.session.expire_all()
    assert [(v.id, v.template_body) for v in prompt.versions] == saved


def test_compare_handles_invalid_choices_and_unpublished_prompts(client, db, make_user):
    prompt = _published_prompt(db, make_user("alice"))
    sign_in(client, "alice")
    base = f"/prompts/{prompt.id}/versions"
    assert client.post(f"{base}/new", data=_edit_form(prompt)).status_code == 302
    url = f"{base}/compare"
    for query in ("", "?from=x&to=2", "?from=1&to=0", "?from=1&to=1"):
        assert client.get(url + query).status_code == 400
    assert client.get(f"{url}?from=1&to=99").status_code == 404
    for status in (PromptStatus.ARCHIVED, PromptStatus.DRAFT, PromptStatus.HIDDEN):
        prompt.status = status
        db.session.commit()
        assert client.get(f"{url}?from=1&to=2").status_code == 404


def test_comparison_escapes_saved_text_and_detects_an_identical_rollback(client, db, make_user):
    prompt = _published_prompt(db, make_user("alice"))
    sign_in(client, "alice")
    base = f"/prompts/{prompt.id}/versions"
    form = {**_edit_form(prompt), "template_body": "<script>alert(1)</script> {{topic}}",
            "variables[topic][label]": "<img src=x>", "change_note": "<b>Edited</b>"}
    assert client.post(f"{base}/new", data=form).status_code == 302
    page = client.get(f"{base}/compare?from=1&to=2").get_data(as_text=True)
    assert "&lt;script&gt;" in page and "<script>alert(1)" not in page
    assert "&lt;img src=x&gt;" in page and "&lt;b&gt;Edited&lt;/b&gt;" in page
    assert client.post(f"{base}/1/rollback", data={"confirm": "yes"}).status_code == 302
    page = client.get(f"{base}/compare?from=1&to=3").get_data(as_text=True)
    assert "identical templates and variable settings" in page
