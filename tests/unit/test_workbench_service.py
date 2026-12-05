"""Workbench validation and rendering rules (FR-12/13)."""
import pytest

from app.services.workbench_service import WorkbenchService, WorkbenchValidationError


def _variable(name, data_type="Text", default_value=None, is_required=False):
    return {
        "name": name,
        "data_type": data_type,
        "default_value": default_value,
        "is_required": is_required,
    }


def test_generate_uses_defaults_and_substitutes_values_without_persisting():
    result = WorkbenchService.generate(
        "Hello {{name}}. You have {{count}} items.",
        [
            _variable("name", default_value="Guest", is_required=True),
            _variable("count", "Number", default_value="2"),
        ],
        {"name": "Ada"},
    )

    assert result == {
        "values": {"name": "Ada", "count": "2"},
        "generated_text": "Hello Ada. You have 2 items.",
        "character_count": 28,
        "word_count": 6,
    }


def test_optional_explicit_empty_value_substitutes_as_empty():
    result = WorkbenchService.generate(
        "Before{{value}}After", [_variable("value", default_value="default")], {"value": ""}
    )

    assert result["generated_text"] == "BeforeAfter"
    assert result["values"]["value"] == ""


def test_required_whitespace_value_is_rejected():
    with pytest.raises(WorkbenchValidationError) as error:
        WorkbenchService.generate("{{topic}}", [_variable("topic", is_required=True)], {"topic": "  "})

    assert error.value.errors == {"topic": "This value is required."}


@pytest.mark.parametrize("value", ["12", "-12", "+1.25", ".5", "12.", "-0.25"])
def test_number_accepts_signed_decimal_values(value):
    result = WorkbenchService.generate("{{amount}}", [_variable("amount", "Number")], {"amount": value})
    assert result["generated_text"] == value


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity", "1e3", "1_000", "one"])
def test_number_rejects_non_decimal_or_non_finite_values(value):
    with pytest.raises(WorkbenchValidationError) as error:
        WorkbenchService.generate("{{amount}}", [_variable("amount", "Number")], {"amount": value})

    assert error.value.errors == {"amount": "Enter a valid number."}


def test_non_object_values_and_unmatched_placeholders_are_rejected():
    with pytest.raises(WorkbenchValidationError) as request_error:
        WorkbenchService.generate("plain text", [], ["not", "an", "object"])
    with pytest.raises(WorkbenchValidationError) as template_error:
        WorkbenchService.generate("{{missing}}", [], {})

    assert "_request" in request_error.value.errors
    assert "_template" in template_error.value.errors
