"""TagService rules for administrators (FR-20, UC-11)."""
import pytest

from app.models import Prompt, Tag
from app.models.enums import PromptStatus, TagCategory
from app.services.errors import ValidationError
from app.services.tag_service import TagService


def _errors(call, *args):
    with pytest.raises(ValidationError) as error:
        call(*args)
    return error.value.errors


def test_add_saves_a_tag_with_its_category(db):
    tag = TagService.add("  Data Cleaning  ", TagCategory.DOMAIN)

    assert tag.id is not None
    assert (tag.name, tag.category) == ("Data Cleaning", TagCategory.DOMAIN)
    assert [t.name for t in TagService.list_all()] == ["Data Cleaning"]


@pytest.mark.parametrize("name", ["", " ", "a", "x" * 31])
def test_add_refuses_a_name_outside_2_to_30_characters(db, name):
    assert _errors(TagService.add, name, TagCategory.TASK) == {"name": "Use 2 to 30 characters."}


def test_add_refuses_a_name_that_exists_in_another_letter_case(db):
    TagService.add("Coding", TagCategory.TASK)

    assert _errors(TagService.add, "CODING", TagCategory.DOMAIN) == {"name": "A tag with this name already exists."}


def test_add_refuses_an_unknown_category(db):
    assert _errors(TagService.add, "Coding", "Language") == {"category": "Choose Domain or Task."}


def test_rename_applies_the_same_checks_and_allows_a_case_change(db):
    coding = TagService.add("Coding", TagCategory.TASK)
    TagService.add("Writing", TagCategory.DOMAIN)

    assert _errors(TagService.rename, coding.id, "writing") == {"name": "A tag with this name already exists."}
    assert _errors(TagService.rename, coding.id, "x") == {"name": "Use 2 to 30 characters."}

    TagService.rename(coding.id, "CODING")
    assert db.session.get(Tag, coding.id).name == "CODING"


def test_rename_and_delete_return_none_for_an_unknown_tag(db):
    assert TagService.rename(999, "Anything") is None
    assert TagService.delete_if_unused(999) is None


def test_delete_removes_an_unused_tag(db):
    tag = TagService.add("Unused", TagCategory.TASK)

    assert TagService.delete_if_unused(tag.id) is True
    assert db.session.get(Tag, tag.id) is None


def test_delete_refuses_a_tag_used_by_any_prompt(db, make_user):
    owner = make_user("alice")
    tag = TagService.add("Translation", TagCategory.TASK)
    db.session.add(Prompt(owner_id=owner.id, title="Draft using it", status=PromptStatus.DRAFT, tags=[tag]))
    db.session.commit()

    assert _errors(TagService.delete_if_unused, tag.id) == {"tag": "Tag in use, rename it instead."}
    assert db.session.get(Tag, tag.id) is not None


def test_usage_counts_counts_prompts_per_tag(db, make_user):
    owner = make_user("alice")
    used = TagService.add("Used", TagCategory.TASK)
    unused = TagService.add("Unused", TagCategory.TASK)
    db.session.add_all([
        Prompt(owner_id=owner.id, title="First prompt", tags=[used]),
        Prompt(owner_id=owner.id, title="Second prompt", tags=[used]),
    ])
    db.session.commit()

    assert TagService.usage_counts() == {used.id: 2}
    assert TagService.usage_counts().get(unused.id, 0) == 0


@pytest.mark.parametrize("operation", ["add", "rename"])
def test_duplicate_that_slips_past_the_check_still_gives_the_error(db, monkeypatch, operation):
    """Two admins saving the same name at once: the unique index catches it, not a 500."""
    TagService.add("Coding", TagCategory.TASK)
    other = TagService.add("Writing", TagCategory.TASK)
    monkeypatch.setattr(TagService, "_name_error", staticmethod(lambda name, ignore_id=None: None))

    with pytest.raises(ValidationError) as error:
        if operation == "add":
            TagService.add("coding", TagCategory.TASK)
        else:
            TagService.rename(other.id, "CODING")

    assert error.value.errors == {"name": "A tag with this name already exists."}
    assert sorted(t.name for t in TagService.list_all()) == ["Coding", "Writing"]
