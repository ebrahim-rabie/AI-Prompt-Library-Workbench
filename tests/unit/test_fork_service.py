"""Unit tests for ForkService (FR-14, UC-13)."""
import pytest

from app.models import Prompt, PromptVariable, PromptVersion, Tag
from app.models.enums import AccountStatus, PromptStatus, TagCategory, TargetModel, VarType
from app.services.errors import PromptNotAvailable
from app.services.fork_service import ForkNotAllowed, ForkService


def _published_prompt(db, owner, *, status=PromptStatus.PUBLISHED, with_versions=True):
    coding = Tag(name="Coding", category=TagCategory.DOMAIN)
    review = Tag(name="Code Review", category=TagCategory.TASK)
    db.session.add_all([coding, review])
    db.session.flush()

    prompt = Prompt(
        owner_id=owner.id,
        title="Code reviewer",
        description="Reviews code snippets",
        target_model=TargetModel.CLAUDE,
        status=status,
        tags=[coding, review],
    )
    if with_versions:
        v1 = PromptVersion(version_number=1, template_body="Old {{lang}}")
        v1.variables.append(PromptVariable(name="lang", label="Old Lang", data_type=VarType.TEXT))
        v2 = PromptVersion(version_number=2, template_body="Review {{language}} with {{strictness}}")
        v2.variables.extend([
            PromptVariable(
                name="language",
                label="Language",
                data_type=VarType.TEXT,
                default_value="Python",
                is_required=True,
            ),
            PromptVariable(
                name="strictness",
                label="Strictness",
                data_type=VarType.NUMBER,
                default_value="5",
                is_required=False,
            ),
        ])
        prompt.versions.extend([v1, v2])

    db.session.add(prompt)
    db.session.commit()
    return prompt


def test_fork_copies_latest_version_variables_tags_and_increments_fork_count(db, make_user):
    author = make_user("forkauthor")
    forker = make_user("forker")
    source = _published_prompt(db, author)

    forked = ForkService.fork_prompt(source.id, forker)

    db.session.refresh(source)
    assert source.fork_count == 1
    assert forked.id != source.id
    assert forked.owner_id == forker.id
    assert forked.original_prompt_id == source.id
    assert forked.status == PromptStatus.DRAFT
    assert forked.title == source.title
    assert forked.description == source.description
    assert forked.target_model == TargetModel.CLAUDE
    assert {tag.name for tag in forked.tags} == {"Coding", "Code Review"}
    assert len(forked.versions) == 1
    assert forked.versions[0].version_number == 1
    assert forked.versions[0].template_body == "Review {{language}} with {{strictness}}"
    assert [
        (v.name, v.label, v.data_type, v.default_value, v.is_required)
        for v in forked.versions[0].variables
    ] == [
        ("language", "Language", VarType.TEXT, "Python", True),
        ("strictness", "Strictness", VarType.NUMBER, "5", False),
    ]


def test_fork_refuses_owner_without_changing_fork_count(db, make_user):
    author = make_user("selfauthor")
    source = _published_prompt(db, author)

    with pytest.raises(ForkNotAllowed):
        ForkService.fork_prompt(source.id, author)

    db.session.refresh(source)
    assert source.fork_count == 0
    assert db.session.query(Prompt).count() == 1


@pytest.mark.parametrize("status", [PromptStatus.DRAFT, PromptStatus.ARCHIVED, PromptStatus.HIDDEN])
def test_fork_refuses_non_published_prompts(db, make_user, status):
    author = make_user("statusauthor")
    forker = make_user("statusforker")
    source = _published_prompt(db, author, status=status)

    with pytest.raises(PromptNotAvailable):
        ForkService.fork_prompt(source.id, forker)

    db.session.refresh(source)
    assert source.fork_count == 0


def test_fork_refuses_suspended_author_missing_and_versionless_prompts(db, make_user):
    author = make_user("suspauthor")
    forker = make_user("suspforker")
    suspended_source = _published_prompt(db, author)
    author.status = AccountStatus.SUSPENDED
    db.session.commit()

    with pytest.raises(PromptNotAvailable):
        ForkService.fork_prompt(suspended_source.id, forker)

    active_author = make_user("noversionauthor")
    versionless = Prompt(
        owner_id=active_author.id,
        title="No versions",
        status=PromptStatus.PUBLISHED,
    )
    db.session.add(versionless)
    db.session.commit()

    with pytest.raises(PromptNotAvailable):
        ForkService.fork_prompt(versionless.id, forker)

    with pytest.raises(PromptNotAvailable):
        ForkService.fork_prompt(999_999, forker)
