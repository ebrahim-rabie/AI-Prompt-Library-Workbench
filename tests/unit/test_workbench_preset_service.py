"""Unit tests for WorkbenchPresetService (Bonus FR-22)."""
import pytest

from app.models import Prompt, PromptVariable, PromptVersion
from app.models.enums import PromptStatus, TargetModel, VarType
from app.services.errors import PromptNotAvailable, ValidationError
from app.services.workbench_preset_service import (
    MAX_PRESETS_PER_PROMPT,
    PresetOwnershipError,
    WorkbenchPresetService,
)


def _published_prompt(db, owner, status=PromptStatus.PUBLISHED):
    prompt = Prompt(
        owner_id=owner.id,
        title="Preset test prompt",
        description="Tests presets",
        target_model=TargetModel.GPT,
        status=status,
    )
    version = PromptVersion(version_number=1, template_body="Write {{topic}} in {{words}} words")
    version.variables.extend([
        PromptVariable(name="topic", label="Topic", data_type=VarType.TEXT, is_required=True),
        PromptVariable(name="words", label="Words", data_type=VarType.NUMBER, default_value="100"),
    ])
    prompt.versions.append(version)
    db.session.add(prompt)
    db.session.commit()
    return prompt


def test_save_list_and_delete_preset_filters_unknown_keys(db, make_user):
    author = make_user("presetauthor")
    member = make_user("presetmember")
    prompt = _published_prompt(db, author)

    saved = WorkbenchPresetService.save_preset(
        member,
        prompt.id,
        name="  Blog Draft  ",
        values={"topic": "Flask", "words": "250", "ignored_extra": "drop-me"},
    )
    assert saved.name == "Blog Draft"
    assert saved.values == {"topic": "Flask", "words": "250"}

    presets = WorkbenchPresetService.list_presets(member, prompt.id)
    assert [p.id for p in presets] == [saved.id]

    assert WorkbenchPresetService.delete_preset(member, prompt.id, saved.id) is True
    assert WorkbenchPresetService.list_presets(member, prompt.id) == []


def test_save_preset_rejects_duplicates_bad_names_and_over_limit(db, make_user):
    author = make_user("limitauthor")
    member = make_user("limitmember")
    prompt = _published_prompt(db, author)

    with pytest.raises(ValidationError):
        WorkbenchPresetService.save_preset(member, prompt.id, name="   ", values={"topic": "x"})

    WorkbenchPresetService.save_preset(member, prompt.id, name="Default", values={"topic": "a"})
    with pytest.raises(ValidationError):
        WorkbenchPresetService.save_preset(member, prompt.id, name="default", values={"topic": "b"})

    for i in range(2, MAX_PRESETS_PER_PROMPT + 1):
        WorkbenchPresetService.save_preset(member, prompt.id, name=f"Preset {i}", values={"topic": f"t{i}"})

    with pytest.raises(ValidationError):
        WorkbenchPresetService.save_preset(member, prompt.id, name="One too many", values={"topic": "x"})


def test_preset_ownership_and_unpublished_prompt_guards(db, make_user):
    author = make_user("guardauthor")
    owner = make_user("presetowner")
    other = make_user("presetother")
    published = _published_prompt(db, author, status=PromptStatus.PUBLISHED)
    draft = _published_prompt(db, author, status=PromptStatus.DRAFT)

    preset = WorkbenchPresetService.save_preset(owner, published.id, name="Mine", values={"topic": "x"})
    with pytest.raises(PresetOwnershipError):
        WorkbenchPresetService.delete_preset(other, published.id, preset.id)

    with pytest.raises(PromptNotAvailable):
        WorkbenchPresetService.list_presets(owner, draft.id)
    with pytest.raises(PromptNotAvailable):
        WorkbenchPresetService.save_preset(owner, draft.id, name="Nope", values={"topic": "x"})
