"""Workbench validation, rendering and export rules (FR-12/13; Design Figure 8)."""
import json
from types import SimpleNamespace

import pytest

from app.services.workbench_service import WorkbenchService, WorkbenchValidationError


def _version(template_body, variables, title="A / useful prompt"):
    return SimpleNamespace(template_body=template_body, variables=variables, version_number=3,
                           prompt=SimpleNamespace(id=7, title=title))


def _variable(name, data_type="Text", default_value=None, is_required=False):
    return {
        "name": name,
        "data_type": data_type,
        "default_value": default_value,
        "is_required": is_required,
    }


def test_generate_uses_defaults_and_substitutes_values_without_persisting():
    version = _version("Hello {{name}}. You have {{count}} items.", [
        _variable("name", default_value="Guest", is_required=True),
        _variable("count", "Number", default_value="2"),
    ])

    result = WorkbenchService.generate_preview(version, {"name": "Ada"})

    assert result == {
        "values": {"name": "Ada", "count": "2"},
        "generated_text": "Hello Ada. You have 2 items.",
        "character_count": 28,
        "word_count": 6,
    }


def test_optional_explicit_empty_value_substitutes_as_empty():
    version = _version("Before{{value}}After", [_variable("value", default_value="default")])

    result = WorkbenchService.generate_preview(version, {"value": ""})

    assert result["generated_text"] == "BeforeAfter"
    assert result["values"]["value"] == ""


def test_required_whitespace_value_is_rejected():
    version = _version("{{topic}}", [_variable("topic", is_required=True)])

    with pytest.raises(WorkbenchValidationError) as error:
        WorkbenchService.generate_preview(version, {"topic": "  "})

    assert error.value.errors == {"topic": "This value is required."}


@pytest.mark.parametrize("value", ["12", "-12", "+1.25", ".5", "12.", "-0.25"])
def test_number_accepts_signed_decimal_values(value):
    version = _version("{{amount}}", [_variable("amount", "Number")])

    result = WorkbenchService.generate_preview(version, {"amount": value})

    assert result["generated_text"] == value


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity", "1e3", "1_000", "one"])
def test_number_rejects_non_decimal_or_non_finite_values(value):
    version = _version("{{amount}}", [_variable("amount", "Number")])

    with pytest.raises(WorkbenchValidationError) as error:
        WorkbenchService.generate_preview(version, {"amount": value})

    assert error.value.errors == {"amount": "Enter a valid number."}


def test_non_object_values_and_unmatched_placeholders_are_rejected():
    with pytest.raises(WorkbenchValidationError) as request_error:
        WorkbenchService.generate_preview(_version("plain text", []), ["not", "an", "object"])
    with pytest.raises(WorkbenchValidationError) as template_error:
        WorkbenchService.generate_preview(_version("{{missing}}", []), {})

    assert "_request" in request_error.value.errors
    assert "_template" in template_error.value.errors


@pytest.mark.parametrize(("text", "expected"), [
    ("", (0, 0)),
    ("one", (3, 1)),
    ("  two   words \n", (15, 2)),
])
def test_count_text_counts_characters_and_words(text, expected):
    assert WorkbenchService.count_text(text) == expected


def test_build_inputs_gives_one_definition_per_variable_with_defaults():
    variables = [
        SimpleNamespace(name="topic", label="Topic", data_type="Text", default_value=None, is_required=True),
        SimpleNamespace(name="count", label="Count", data_type="Number", default_value="3", is_required=False),
    ]

    inputs = WorkbenchService.build_inputs(SimpleNamespace(variables=variables))

    assert inputs == [
        {"name": "topic", "label": "Topic", "data_type": "Text", "default_value": "", "is_required": True},
        {"name": "count", "label": "Count", "data_type": "Number", "default_value": "3", "is_required": False},
    ]


def test_export_builds_text_and_json_files():
    version = _version("Hello {{name}}", [_variable("name")])

    text_file = WorkbenchService.export(version, {"name": "Ada"}, "md")
    json_file = WorkbenchService.export(version, {"name": "Ada"}, "json")

    assert text_file.filename == "A_useful_prompt-v3.md"
    assert text_file.mimetype == "text/markdown"
    assert text_file.content == b"Hello Ada"
    assert json.loads(json_file.content) == {
        "title": "A / useful prompt",
        "version_number": 3,
        "values": {"name": "Ada"},
        "generated_text": "Hello Ada",
    }
