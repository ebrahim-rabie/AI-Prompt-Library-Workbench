"""Variable settings through the draft editor (FR-05, UC-07)."""

from app.models import Prompt, PromptVariable, PromptVersion
from app.models.enums import VarType
from tests.conftest import sign_in


def test_draft_variables_round_trip_and_sync(client, db, make_user):
    owner = make_user("alice")
    sign_in(client, owner.username)
    response = client.post("/prompts/new", data={
        "title": "Explain a topic",
        "template_body": "Explain {{topic}} to {{audience}}. Quiz me on {{topic}}.",
        "variables[topic][label]": "Subject",
        "variables[topic][data_type]": VarType.LONG_TEXT,
        "variables[topic][default_value]": "Recursion",
        "variables[topic][is_required]": "1",
        "variables[audience][label]": "Audience",
        "variables[unused][label]": "Ignore this field",
    })
    assert response.status_code == 302

    version = db.session.scalars(db.select(Prompt)).one().latest_version()
    topic, audience = version.variables
    assert [topic.name, audience.name] == ["topic", "audience"]
    assert (topic.label, topic.data_type, topic.default_value, topic.is_required) == (
        "Subject", VarType.LONG_TEXT, "Recursion", True,
    )
    topic_id, audience_id = topic.id, audience.id

    edit_url = response.headers["Location"]
    page = client.get(edit_url).get_data(as_text=True)
    assert page.count('data-variable-name="topic"') == 1
    assert 'value="Subject"' in page
    assert 'value="LongText" selected' in page
    assert "Recursion</textarea>" in page

    response = client.post(edit_url, data={
        "title": "Explain to an audience",
        "template_body": "Teach {{audience}} with {{count}} examples.",
        "variables[count][label]": "Examples",
        "variables[count][data_type]": VarType.NUMBER,
        "variables[count][default_value]": "3",
    })
    assert response.status_code == 302
    assert db.session.get(PromptVariable, topic_id) is None
    audience, count = version.variables
    assert (audience.id, audience.label) == (audience_id, "Audience")
    assert (count.name, count.data_type, count.default_value, count.is_required) == (
        "count", VarType.NUMBER, "3", False,
    )


def test_draft_variable_limit_counts_distinct_names(client, db, make_user):
    sign_in(client, make_user("alice").username)
    body = " ".join(f"{{{{v{index}}}}}" for index in range(10)) + " {{v0}}"
    response = client.post("/prompts/new", data={"title": "Ten variables", "template_body": body})
    assert response.status_code == 302
    version = db.session.scalars(db.select(Prompt)).one().latest_version()
    assert len(version.variables) == 10

    response = client.post(response.headers["Location"], data={
        "title": "Eleven variables", "template_body": body + " {{extra}}",
    })
    assert response.status_code == 400
    assert "Use at most 10 distinct variables." in response.get_data(as_text=True)
    assert version.template_body == body
    assert len(version.variables) == 10


def test_invalid_variable_settings_redisplay_field_errors(client, db, make_user):
    sign_in(client, make_user("alice").username)
    label = "x" * 101
    response = client.post("/prompts/new", data={
        "title": "Variable settings",
        "template_body": "Tell me about {{topic}}",
        "variables[topic][label]": label,
        "variables[topic][data_type]": "unsupported",
        "variables[topic][default_value]": "x" * 501,
    })
    assert response.status_code == 400
    page = response.get_data(as_text=True)
    assert f'value="{label}"' in page
    assert "Keep the label to 100 characters or fewer." in page
    assert "Choose Text, Long Text, or Number." in page
    assert "Keep the default to 500 characters or fewer." in page
    assert db.session.scalars(db.select(Prompt)).first() is None


def test_existing_draft_without_variable_records_gets_defaults(client, db, make_user):
    owner = make_user("alice")
    sign_in(client, owner.username)
    draft = Prompt(owner_id=owner.id, title="Old draft")
    draft.versions.append(PromptVersion(version_number=1, template_body="Explain {{topic}}"))
    db.session.add(draft)
    db.session.commit()

    edit_url = f"/prompts/{draft.id}/edit"
    page = client.get(edit_url).get_data(as_text=True)
    assert 'data-variable-name="topic"' in page and 'value="topic"' in page
    response = client.post(edit_url, data={"title": draft.title, "template_body": "Explain {{topic}}"})
    assert response.status_code == 302
    variable, = draft.latest_version().variables
    assert (variable.name, variable.label, variable.data_type, variable.default_value, variable.is_required) == (
        "topic", "topic", VarType.TEXT, None, False,
    )
