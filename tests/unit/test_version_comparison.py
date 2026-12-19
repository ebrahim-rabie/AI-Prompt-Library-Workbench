"""FR-21 compares saved content independently of the current editor."""

from app.models import Prompt, PromptVariable, PromptVersion
from app.patterns.adapters.version_diff import diff_template
from app.services.version_service import VersionService


def test_diff_preserves_whitespace_unicode_and_placeholders():
    before = "\nExplain  {{topic}}!\nمرحبا\n"
    after = "\nExplain  {{subject}}!\nمرحبا\n"
    left, right = diff_template(before, after)
    assert "".join(text for _, text in left) == before
    assert "".join(text for _, text in right) == after
    assert [text for changed, text in left if changed] == ["{{topic}}"]
    assert [text for changed, text in right if changed] == ["{{subject}}"]


def test_variable_only_changes_are_detected_even_when_template_is_unchanged():
    prompt = Prompt()
    for number, required in [(1, True), (2, False)]:
        version = PromptVersion(version_number=number, template_body="Explain {{topic}}")
        version.variables.append(PromptVariable(name="topic", label="Subject", is_required=required))
        prompt.versions.append(version)
    result = VersionService.compare_versions(prompt, 1, 2)
    assert not result["template_changed"]
    (name, old, new), = result["variable_changes"]
    assert name == "topic" and old[-1] is True and new[-1] is False


def test_version_numbers_are_scoped_to_one_prompt():
    first = Prompt(versions=[PromptVersion(version_number=1, template_body="First")])
    other = Prompt(versions=[PromptVersion(version_number=2, template_body="Second")])
    assert VersionService.compare_versions(first, 1, 2) is None
    assert VersionService.compare_versions(other, 1, 2) is None
