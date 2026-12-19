"""Unit tests for Bonus 1D design patterns: Strategy and Adapter."""
from datetime import datetime
import json

import pytest

from app.models import Prompt, PromptVariable, PromptVersion
from app.models.enums import PromptStatus, TargetModel, VarType
from app.patterns.adapters import FilenameSanitizer, WerkzeugFilenameAdapter
from app.patterns.strategies import (
    DEFAULT_EXPORT_REGISTRY,
    DEFAULT_SORT_REGISTRY,
    ExportFormatStrategy,
    ExportStrategyRegistry,
    PromptSortStrategy,
    SortStrategyRegistry,
    NewestSortStrategy,
)
from app.services.search_service import SearchService
from app.services.workbench_service import WorkbenchService


class _AlphabeticalSortStrategy(PromptSortStrategy):
    """Custom strategy proving SearchService is open for extension without modification."""

    key = "title_asc"
    label = "Title A-Z"

    def apply(self, query):
        return query.order_by(Prompt.title.asc(), Prompt.id.asc())


class _XmlExportStrategy(ExportFormatStrategy):
    """Custom export format proving WorkbenchService supports new formats without editing it."""

    format_name = "xml"
    extension = "xml"
    mimetype = "application/xml"

    def serialize(self, *, prompt_title, version_number, values, generated_text):
        return f"<prompt version='{version_number}'>{generated_text}</prompt>".encode("utf-8")


class _StubFilenameSanitizer(FilenameSanitizer):
    """Test double verifying WorkbenchService depends only on the FilenameSanitizer interface."""

    def build_export_filename(self, *, title, version_number, extension, fallback_id):
        return f"custom-{fallback_id}-v{version_number}.{extension}"


def test_sort_strategy_registry_accepts_new_strategy_without_modifying_search_service(db, make_user):
    owner = make_user("strategyauthor")
    p_zebra = Prompt(
        owner_id=owner.id,
        title="Zebra prompt",
        status=PromptStatus.PUBLISHED,
        created_at=datetime(2026, 1, 2),
    )
    p_alpha = Prompt(
        owner_id=owner.id,
        title="Alpha prompt",
        status=PromptStatus.PUBLISHED,
        created_at=datetime(2026, 1, 1),
    )
    db.session.add_all([p_zebra, p_alpha])
    db.session.commit()

    registry = SortStrategyRegistry([NewestSortStrategy(), _AlphabeticalSortStrategy()])
    results = SearchService.search_published(sort="title_asc", sort_registry=registry)
    assert [p.id for p in results.items] == [p_alpha.id, p_zebra.id]
    assert registry.normalize("unknown") == "newest"
    assert DEFAULT_SORT_REGISTRY.keys() == {"newest", "highest_rated", "most_forked"}


def test_export_strategy_registry_serializes_builtin_and_custom_formats(db, make_user):
    owner = make_user("exportauthor")
    prompt = Prompt(
        owner_id=owner.id,
        title="Release Notes",
        target_model=TargetModel.GPT,
        status=PromptStatus.PUBLISHED,
    )
    version = PromptVersion(version_number=2, template_body="Summary: {{topic}}")
    version.variables.append(PromptVariable(name="topic", label="Topic", data_type=VarType.TEXT))
    prompt.versions.append(version)
    db.session.add(prompt)
    db.session.commit()

    # Built-in JSON strategy via DEFAULT_EXPORT_REGISTRY.
    json_payload = WorkbenchService.export(version, {"topic": "v2"}, "json")
    assert json_payload.filename == "Release_Notes-v2.json"
    assert json_payload.mimetype == "application/json; charset=utf-8"
    parsed = json.loads(json_payload.content.decode("utf-8"))
    assert parsed == {
        "title": "Release Notes",
        "version_number": 2,
        "values": {"topic": "v2"},
        "generated_text": "Summary: v2",
    }

    # Custom XML strategy + custom FilenameSanitizer injected without changing WorkbenchService.
    custom_registry = ExportStrategyRegistry([_XmlExportStrategy()])
    xml_payload = WorkbenchService.export(
        version,
        {"topic": "v2"},
        "xml",
        export_registry=custom_registry,
        filename_sanitizer=_StubFilenameSanitizer(),
    )
    assert xml_payload.filename == f"custom-{prompt.id}-v2.xml"
    assert xml_payload.mimetype == "application/xml"
    assert xml_payload.content == b"<prompt version='2'>Summary: v2</prompt>"

    with pytest.raises(KeyError):
        DEFAULT_EXPORT_REGISTRY.get("yaml")


def test_werkzeug_filename_adapter_handles_normal_unicode_and_long_titles():
    adapter = WerkzeugFilenameAdapter(max_stem_length=20)

    assert adapter.build_export_filename(
        title="Code Review Helper!", version_number=1, extension="md", fallback_id=7
    ) == "Code_Review_Helper-v1.md"

    # Symbol-only or non-ASCII titles where secure_filename returns "" fall back cleanly.
    assert adapter.build_export_filename(
        title="***!!!***", version_number=3, extension="txt", fallback_id=42
    ) == "prompt-42-v3.txt"

    # Very long titles are capped cleanly without trailing punctuation.
    long_name = adapter.build_export_filename(
        title="A" * 120, version_number=2, extension="json", fallback_id=9
    )
    assert long_name == f"{'A' * 20}-v2.json"
