"""VersionService.validate_for_publish rules (UC-09, FR-07; Design Figure 6)."""
from types import SimpleNamespace

import pytest

from app.services.errors import ValidationError
from app.services.version_service import VersionService


def _prompt(*, title="Summarize an article", description="A useful summary", target_model="GPT",
            tags=("Writing",), body="Summarize {{topic}}", names=("topic",), version_number=1):
    version = SimpleNamespace(
        version_number=version_number,
        template_body=body,
        variables=[SimpleNamespace(name=name) for name in names],
    )
    return SimpleNamespace(title=title, description=description, target_model=target_model,
                           tags=list(tags), latest_version=lambda: version)


def _errors(prompt):
    with pytest.raises(ValidationError) as error:
        VersionService.validate_for_publish(prompt)
    return error.value.errors


def test_a_complete_draft_passes():
    assert VersionService.validate_for_publish(_prompt()) is None


def test_all_problems_are_reported_together():
    errors = _errors(_prompt(title="bad", description=" ", target_model=None, tags=(), body=" ", names=()))

    assert errors == {
        "title": "Enter a title between 5 and 100 characters.",
        "description": "Enter a description.",
        "target_model": "Choose a target model.",
        "tag_ids": "Add at least one tag.",
        "template_body": "Enter a non-empty template.",
    }


@pytest.mark.parametrize(("changes", "field", "message"), [
    ({"title": "x" * 101}, "title", "Keep the title to 100 characters or fewer."),
    ({"description": "x" * 501}, "description", "Keep the description to 500 characters or fewer."),
    ({"tags": tuple(f"tag{i}" for i in range(6))}, "tag_ids", "Select no more than 5 tags."),
    ({"version_number": 2}, "template_body", "This draft has no working version 1 to publish."),
    ({"body": "x" * 5_001, "names": ()}, "template_body", "Keep the template to 5,000 characters or fewer."),
    ({"body": "Summarize {{bad name}} {{topic}}"}, "template_body",
     "Use valid placeholder names inside double braces."),
    ({"names": ("topic", "topic")}, "variable_names", "Each variable name must be unique."),
    ({"names": ()}, "variable_names", "Add a variable for each placeholder: topic."),
    ({"names": ("topic", "extra")}, "variable_names", "Remove variables that are not used: extra."),
])
def test_each_rule_has_its_own_message(changes, field, message):
    assert _errors(_prompt(**changes))[field] == message


def test_more_than_ten_variables_is_refused():
    names = tuple(f"v{i}" for i in range(11))
    body = " ".join(f"{{{{{name}}}}}" for name in names)

    assert _errors(_prompt(body=body, names=names))["variable_names"] == "Define no more than 10 variables."


def test_placeholder_longer_than_fifty_characters_is_invalid_not_missing():
    long_name = "a" * 51

    errors = _errors(_prompt(body=f"Hi {{{{{long_name}}}}}", names=()))

    # The editor cannot create a variable that long, so do not ask for one.
    assert errors == {"template_body": "Use valid placeholder names inside double braces."}


def test_form_check_lists_publish_problems_for_unsaved_fields():
    problems = VersionService.publish_problems_in_form({
        "title": "bad", "description": "", "target_model": "", "tag_ids": [],
        "template_body": "Summarize {{topic}}",
    })

    assert problems == {
        "title": "Enter a title between 5 and 100 characters.",
        "description": "Enter a description.",
        "target_model": "Choose a target model.",
        "tag_ids": "Add at least one tag.",
    }
