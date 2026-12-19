"""Integration tests for FR-22 Workbench Saved Presets routes and UI."""
from app.models import Prompt, PromptVariable, PromptVersion
from app.models.enums import PromptStatus, TargetModel, VarType
from tests.conftest import sign_in


def _published_prompt(db, owner):
    prompt = Prompt(
        owner_id=owner.id,
        title="Preset UI Prompt",
        description="Has variables for presets",
        target_model=TargetModel.CLAUDE,
        status=PromptStatus.PUBLISHED,
    )
    version = PromptVersion(version_number=1, template_body="Explain {{concept}}")
    version.variables.append(PromptVariable(name="concept", label="Concept", data_type=VarType.TEXT, is_required=True))
    prompt.versions.append(version)
    db.session.add(prompt)
    db.session.commit()
    return prompt


def test_guest_cannot_access_preset_api_and_does_not_see_preset_panel(client, db, make_user):
    author = make_user("pui_author")
    prompt = _published_prompt(db, author)

    assert client.get(f"/prompts/{prompt.id}/workbench/presets").status_code == 401
    assert client.post(f"/prompts/{prompt.id}/workbench/presets", json={"name": "A", "values": {}}).status_code == 401

    guest_html = client.get(f"/prompts/{prompt.id}").get_data(as_text=True)
    assert "data-presets-panel" not in guest_html


def test_signed_in_user_can_create_list_delete_presets_and_other_user_gets_403(client, db, make_user):
    author = make_user("pcrud_author")
    make_user("pcrud_alice")
    make_user("pcrud_bob")
    prompt = _published_prompt(db, author)

    sign_in(client, "pcrud_alice")
    signed_in_html = client.get(f"/prompts/{prompt.id}").get_data(as_text=True)
    assert "data-presets-panel" in signed_in_html

    create_resp = client.post(
        f"/prompts/{prompt.id}/workbench/presets",
        json={"name": "Exam review", "values": {"concept": "Strategy pattern"}},
    )
    assert create_resp.status_code == 201
    preset_id = create_resp.get_json()["preset"]["id"]

    list_resp = client.get(f"/prompts/{prompt.id}/workbench/presets")
    assert list_resp.status_code == 200
    assert [p["name"] for p in list_resp.get_json()["presets"]] == ["Exam review"]

    # Another user gets 403 when trying to delete Alice's preset.
    client.post("/logout")
    sign_in(client, "pcrud_bob")
    assert client.delete(f"/prompts/{prompt.id}/workbench/presets/{preset_id}").status_code == 403

    # Alice can delete her own preset.
    client.post("/logout")
    sign_in(client, "pcrud_alice")
    assert client.delete(f"/prompts/{prompt.id}/workbench/presets/{preset_id}").status_code == 200
    assert client.get(f"/prompts/{prompt.id}/workbench/presets").get_json()["presets"] == []
