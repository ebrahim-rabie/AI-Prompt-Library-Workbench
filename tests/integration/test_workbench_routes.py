"""Workbench preview and export HTTP behavior (FR-12/13)."""
import json

import pytest

from app import create_app
from app.extensions import db as _db
from app.models import Prompt, PromptVariable, PromptVersion
from app.models.enums import AccountStatus, PromptStatus


def _make_prompt(db, owner, *, status=PromptStatus.PUBLISHED, with_version=True):
    prompt = Prompt(owner=owner, title="A / useful prompt", status=status)
    if with_version:
        prompt.versions.append(PromptVersion(
            version_number=1,
            template_body="Hello {{name}}",
            variables=[PromptVariable(
                name="name", label="Name", data_type="Text", is_required=True,
            )],
        ))
    db.session.add(prompt)
    db.session.flush()
    return prompt


def test_preview_uses_latest_version_and_returns_counts(client, db, make_user):
    owner = make_user("workbenchpreview")
    prompt = _make_prompt(db, owner)
    prompt.versions.append(PromptVersion(
        version_number=2,
        template_body="Welcome, {{name}}!",
        variables=[PromptVariable(
            name="name", label="Name", data_type="Text", is_required=True,
        )],
    ))
    db.session.commit()

    response = client.post(f"/prompts/{prompt.id}/workbench/preview", json={"name": "Ada"})

    assert response.status_code == 200
    assert response.get_json() == {
        "title": "A / useful prompt",
        "version_number": 2,
        "values": {"name": "Ada"},
        "generated_text": "Welcome, Ada!",
        "character_count": 13,
        "word_count": 2,
    }
    assert prompt.versions[0].template_body == "Hello {{name}}"


def test_preview_returns_field_errors_for_required_and_number_values(client, db, make_user):
    owner = make_user("workbenchinvalid")
    prompt = Prompt(owner=owner, title="Validate this", status=PromptStatus.PUBLISHED)
    prompt.versions.append(PromptVersion(
        version_number=1,
        template_body="{{topic}} {{count}}",
        variables=[
            PromptVariable(name="topic", label="Topic", is_required=True),
            PromptVariable(name="count", label="Count", data_type="Number"),
        ],
    ))
    db.session.add(prompt)
    db.session.commit()

    response = client.post(f"/prompts/{prompt.id}/workbench/preview", json={"topic": " ", "count": "NaN"})

    assert response.status_code == 400
    assert response.get_json()["errors"] == {
        "topic": "This value is required.",
        "count": "Enter a valid number.",
    }


@pytest.mark.parametrize("status", [PromptStatus.DRAFT, PromptStatus.ARCHIVED, PromptStatus.HIDDEN])
def test_unavailable_prompt_statuses_are_not_previewable(client, db, make_user, status):
    owner = make_user(f"unavailable{status.lower()}")
    prompt = _make_prompt(db, owner, status=status)
    db.session.commit()

    response = client.post(f"/prompts/{prompt.id}/workbench/preview", json={"name": "Ada"})

    assert response.status_code == 404
    assert response.get_json() == {"error": "Prompt not available."}


def test_published_prompt_of_a_suspended_owner_is_not_in_the_workbench(client, db, make_user):
    """FR-19 hides a suspended user's prompts; the Workbench must not show them either."""
    owner = make_user("suspendedauthor")
    prompt = _make_prompt(db, owner)
    owner.status = AccountStatus.SUSPENDED
    db.session.commit()

    page = client.get(f"/prompts/{prompt.id}/workbench")
    preview = client.post(f"/prompts/{prompt.id}/workbench/preview", json={"name": "Ada"})
    export = client.post(f"/prompts/{prompt.id}/workbench/export/txt", json={"name": "Ada"})

    assert page.status_code == preview.status_code == export.status_code == 404
    assert "Hello" not in page.get_data(as_text=True)


def test_missing_version_and_missing_prompt_are_unavailable(client, db, make_user):
    owner = make_user("workbenchversionless")
    prompt = _make_prompt(db, owner, with_version=False)
    db.session.commit()

    no_version = client.post(f"/prompts/{prompt.id}/workbench/preview", json={})
    missing = client.post("/prompts/999999/workbench/preview", json={})

    assert no_version.status_code == missing.status_code == 404


@pytest.mark.parametrize(
    ("export_format", "expected_type"),
    [("txt", "text/plain"), ("md", "text/markdown"), ("json", "application/json")],
)
def test_export_formats_return_attachments(client, db, make_user, export_format, expected_type):
    owner = make_user(f"export{export_format}")
    prompt = _make_prompt(db, owner)
    db.session.commit()

    response = client.post(
        f"/prompts/{prompt.id}/workbench/export/{export_format}", json={"name": "Ada"}
    )

    assert response.status_code == 200
    assert response.mimetype == expected_type
    assert "attachment;" in response.headers["Content-Disposition"]
    if export_format == "json":
        assert json.loads(response.get_data(as_text=True)) == {
            "title": "A / useful prompt",
            "version_number": 1,
            "values": {"name": "Ada"},
            "generated_text": "Hello Ada",
        }
    else:
        assert response.get_data(as_text=True) == "Hello Ada"


def test_unsupported_export_format_is_rejected(client, db, make_user):
    owner = make_user("unsupportedexport")
    prompt = _make_prompt(db, owner)
    db.session.commit()

    response = client.post(f"/prompts/{prompt.id}/workbench/export/pdf", json={"name": "Ada"})

    assert response.status_code == 400
    assert "txt, md, or json" in response.get_json()["error"]


def test_workbench_preview_requires_csrf_when_protection_is_enabled():
    app = create_app("testing", overrides={"WTF_CSRF_ENABLED": True})
    with app.app_context():
        _db.create_all()
        try:
            response = app.test_client().post("/prompts/1/workbench/preview", json={})
            assert response.status_code == 400
            assert "form expired" in response.get_data(as_text=True).lower()
        finally:
            _db.session.remove()
            _db.drop_all()


def test_show_inputs_lists_variables_of_published_prompts_only(client, db, make_user):
    owner = make_user("showinputs")
    published = _make_prompt(db, owner)
    draft = _make_prompt(db, owner, status=PromptStatus.DRAFT)
    db.session.commit()

    response = client.get(f"/prompts/{published.id}/workbench")

    assert response.status_code == 200
    assert response.get_json() == {
        "title": "A / useful prompt",
        "version_number": 1,
        "inputs": [{"name": "name", "label": "Name", "data_type": "Text",
                    "default_value": "", "is_required": True}],
    }
    assert client.get(f"/prompts/{draft.id}/workbench").status_code == 404


@pytest.mark.parametrize("export_format", ["txt", "md", "json"])
def test_export_content_type_names_the_charset_once(client, db, make_user, export_format):
    owner = make_user(f"charset{export_format}")
    prompt = _make_prompt(db, owner)
    db.session.commit()

    response = client.post(f"/prompts/{prompt.id}/workbench/export/{export_format}", json={"name": "Ada"})

    assert response.headers["Content-Type"].lower().count("charset=utf-8") == 1
