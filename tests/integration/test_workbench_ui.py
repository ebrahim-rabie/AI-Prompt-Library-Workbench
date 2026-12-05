"""Workbench form markup and client asset contract (FR-12/13)."""
from flask import render_template

from app.models import Prompt, PromptVariable, PromptVersion
from app.models.enums import PromptStatus
from app.services.workbench_service import WorkbenchService
from tests.conftest import sign_in


def test_workbench_partial_renders_latest_version_fields_and_safe_dom_hooks(app, db, make_user, client):
    owner = make_user("workbenchui")
    prompt = Prompt(owner=owner, title="UI prompt", status=PromptStatus.PUBLISHED)
    version = PromptVersion(
        version_number=3,
        template_body="Hello {{name}}",
        variables=[PromptVariable(
            name="name", label="Name <script>", data_type="Text", default_value="<Ada>", is_required=True,
        )],
    )
    prompt.versions.append(version)
    db.session.add(prompt)
    db.session.commit()

    with app.test_request_context("/"):
        markup = render_template("partials/_workbench.html", prompt=prompt, version=version,
                                 workbench_inputs=WorkbenchService.build_inputs(version))

    script_response = client.get("/static/js/workbench.js")
    script = script_response.get_data(as_text=True)

    assert f'data-preview-url="/prompts/{prompt.id}/workbench/preview"' in markup
    assert f'data-export-url="/prompts/{prompt.id}/workbench/export/"' in markup
    assert "Name &lt;script&gt;" in markup
    assert "value=\"&lt;Ada&gt;\"" in markup
    assert "data-character-count" in markup and "data-word-count" in markup
    assert "data-copy-button" in markup and "data-export-button" in markup
    assert script_response.status_code == 200
    assert "output.textContent = data.generated_text" in script
    assert "X-CSRFToken" in script


def test_published_details_page_includes_workbench_for_latest_version(client, db, make_user):
    owner = make_user("workbenchdetails")
    prompt = Prompt(owner=owner, title="Details Workbench", status=PromptStatus.PUBLISHED)
    prompt.versions.extend([
        PromptVersion(
            version_number=1,
            template_body="Old template {{old_topic}}",
            variables=[PromptVariable(name="old_topic", label="Old topic")],
        ),
        PromptVersion(
            version_number=2,
            template_body="Latest template {{latest_topic}}",
            variables=[PromptVariable(
                name="latest_topic", label="Latest topic", default_value="Research",
                is_required=True,
            )],
        ),
    ])
    db.session.add(prompt)
    db.session.commit()

    response = client.get(f"/prompts/{prompt.id}")
    page = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Workbench" in page
    assert "Version 2" in page
    assert "Latest template {{latest_topic}}" in page
    assert "Old template" not in page
    assert 'name="latest_topic"' in page
    assert 'value="Research"' in page
    assert f'data-preview-url="/prompts/{prompt.id}/workbench/preview"' in page


def test_workbench_is_not_shown_for_unpublished_prompts(client, db, make_user):
    owner = make_user("privateworkbench")
    prompts = []
    for index, status in enumerate((PromptStatus.DRAFT, PromptStatus.ARCHIVED, PromptStatus.HIDDEN), start=1):
        prompt = Prompt(owner=owner, title=f"Private prompt {index}", status=status)
        prompt.versions.append(PromptVersion(
            version_number=1,
            template_body=f"Private template {index} {{{{var}}}}",
            variables=[PromptVariable(name="var", label="Value")],
        ))
        db.session.add(prompt)
        prompts.append(prompt)
    db.session.commit()

    for prompt in prompts:
        public_page = client.get(f"/prompts/{prompt.id}").get_data(as_text=True)
        assert "Prompt not available" in public_page
        assert "data-workbench" not in public_page
        assert "Private template" not in public_page

    sign_in(client, owner.username)
    for prompt in prompts:
        owner_page = client.get(f"/prompts/{prompt.id}").get_data(as_text=True)
        assert "data-workbench" not in owner_page
