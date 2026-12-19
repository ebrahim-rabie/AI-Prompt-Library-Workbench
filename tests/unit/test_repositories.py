"""Repository boundaries and shared transaction behaviour."""

import ast
from pathlib import Path

import pytest

from app.models import Prompt, Tag
from app.models.enums import TagCategory
from app.repositories.prompt_repository import PromptRepository
from app.repositories.tag_repository import TagRepository
from app.repositories.transaction import transaction


def test_web_and_service_layers_do_not_issue_queries():
    root = Path(__file__).resolve().parents[2] / "src" / "app"
    violations = []
    for layer in ("controllers", "middleware", "services"):
        for path in (root / layer).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and (
                    node.attr in {"query", "filter_by", "order_by", "paginate"}
                    or isinstance(node.value, ast.Name) and node.value.id == "db"
                ):
                    violations.append(f"{path.relative_to(root)}:{node.lineno}")
    assert not violations, violations


def test_one_failure_rolls_back_writes_across_repositories(db, make_user):
    owner = make_user()
    tag = Tag(name="Writing", category=TagCategory.DOMAIN)
    prompt = Prompt(owner_id=owner.id, title="Write a short story", tags=[tag])

    with pytest.raises(RuntimeError, match="cancel"):
        with transaction():
            TagRepository.add(tag)
            PromptRepository.add(prompt)
            db.session.flush()
            prompt_id = prompt.id
            raise RuntimeError("cancel")

    assert PromptRepository.get(prompt_id) is None
    assert not TagRepository.name_taken("Writing")
