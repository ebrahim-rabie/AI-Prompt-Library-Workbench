"""Workbench form markup and client asset contract (FR-12/13)."""
from flask import render_template

from app.models import Prompt, PromptVariable, PromptVersion
from app.models.enums import PromptStatus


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
        markup = render_template("partials/_workbench.html", prompt=prompt, version=version)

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
