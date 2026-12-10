"""Saving an edit to a published prompt (FR-08, UC-10)."""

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


def test_failed_version_write_rolls_back_text_variables_and_metadata(client, db, make_user, monkeypatch):
    prompt = _published_prompt(db, make_user("alice"))
    sign_in(client, "alice")
    edit_url = f"/prompts/{prompt.id}/versions/new"
    form = _edit_form(prompt)

    def fail_commit():
        db.session.flush()
        raise SQLAlchemyError("simulated commit failure")

    monkeypatch.setattr(db.session, "commit", fail_commit)
    assert client.post(edit_url, data=form).status_code == 503
    assert prompt.title == "Original prompt"
    assert [version.version_number for version in prompt.versions] == [1]
    assert prompt.latest_version().template_body == "Summarize {{topic}}"
    assert prompt.latest_version().variables[0].label == "Subject"
