"""WorkbenchService (Design Figure 3) - test a prompt with values, copy and export (FR-12, FR-13; UC-12).

build_inputs(), generate_preview(), count_text() and export() follow Design Figure 8.
Nothing is sent to an AI model and nothing is saved: the database is only read.
"""

import re
from collections import namedtuple

from ..extensions import db
from ..models import Prompt
from ..models.enums import PromptStatus
from ..patterns.adapters import DEFAULT_FILENAME_SANITIZER
from ..patterns.strategies import DEFAULT_EXPORT_REGISTRY

PLACEHOLDER_RE = re.compile(r"\{\{([A-Za-z_][A-Za-z0-9_]*)\}\}")
NUMBER_RE = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)\Z")
MAX_GENERATED_CHARS = 1_000_000

FilePayload = namedtuple("FilePayload", "filename mimetype content")


class WorkbenchValidationError(Exception):
    """Invalid Workbench values, mapped by variable name or ``_template``."""

    def __init__(self, errors):
        super().__init__("Invalid Workbench values")
        self.errors = dict(errors)


class WorkbenchService:
    EXPORT_FORMATS = DEFAULT_EXPORT_REGISTRY.supported_formats()

    @staticmethod
    def published_version(prompt_id):
        """The latest version of a published prompt, or None when there is none to test."""
        prompt = db.session.scalars(
            db.select(Prompt).where(Prompt.id == prompt_id, Prompt.status == PromptStatus.PUBLISHED)
        ).one_or_none()
        return prompt.latest_version() if prompt else None

    @staticmethod
    def build_inputs(version):
        """One input definition per variable of the version, with its default value."""
        return [
            {
                "name": variable.name,
                "label": variable.label,
                "data_type": variable.data_type,
                "default_value": variable.default_value or "",
                "is_required": bool(variable.is_required),
            }
            for variable in version.variables
        ]

    @staticmethod
    def generate_preview(version, inputs):
        """Check the values and replace every placeholder (Design Figure 8).

        Returns the PreviewResult as a dict: values, generated_text, character_count
        and word_count. Raises WorkbenchValidationError with the field errors.
        """
        return _render(version.template_body, version.variables, inputs)

    @staticmethod
    def count_text(text):
        """Return (character count, word count) of the generated text."""
        return len(text), len(text.split())

    @staticmethod
    def export(
        version,
        inputs,
        export_format,
        *,
        export_registry=DEFAULT_EXPORT_REGISTRY,
        filename_sanitizer=DEFAULT_FILENAME_SANITIZER,
    ):
        """Build the download for the requested format using ExportFormatStrategy and FilenameSanitizer."""
        result = WorkbenchService.generate_preview(version, inputs)
        prompt = version.prompt
        strategy = export_registry.get(export_format)
        content = strategy.serialize(
            prompt_title=prompt.title,
            version_number=version.version_number,
            values=result["values"],
            generated_text=result["generated_text"],
        )
        filename = filename_sanitizer.build_export_filename(
            title=prompt.title,
            version_number=version.version_number,
            extension=strategy.extension,
            fallback_id=prompt.id,
        )
        return FilePayload(
            filename=filename,
            mimetype=strategy.mimetype,
            content=content,
        )


def _render(template_body, variables, submitted_values):
    """Validate the values and render the template without writing to the database.

    ``variables`` may be PromptVariable models or dictionaries containing
    name, data_type, default_value, and is_required. Values omitted from the
    submitted mapping use their defaults; explicitly submitted empty values
    remain empty and are checked against the required flag.
    """
    if not isinstance(submitted_values, dict):
        raise WorkbenchValidationError({"_request": "Send variable values as an object."})

    variable_by_name = {}
    for variable in variables:
        if isinstance(variable, dict):
            name = variable.get("name")
            get_value = variable.get
        else:
            name = getattr(variable, "name", None)
            get_value = lambda key, default=None, item=variable: getattr(item, key, default)
        if not isinstance(name, str) or not name:
            continue
        variable_by_name[name] = {
            "data_type": get_value("data_type"),
            "default_value": get_value("default_value"),
            "is_required": bool(get_value("is_required", False)),
        }

    values = {}
    errors = {}
    for name, variable in variable_by_name.items():
        if name in submitted_values:
            value = submitted_values[name]
        else:
            value = variable["default_value"]
        if value is None:
            value = ""
        if not isinstance(value, str):
            errors[name] = "Enter this value as text."
            continue

        if variable["is_required"] and not value.strip():
            errors[name] = "This value is required."
            continue

        if variable["data_type"] == "Number" and value.strip():
            if not NUMBER_RE.fullmatch(value.strip()):
                errors[name] = "Enter a valid number."
                continue
        values[name] = value

    template_body = template_body or ""
    referenced_names = set(PLACEHOLDER_RE.findall(template_body))
    missing_variables = referenced_names - variable_by_name.keys()
    if missing_variables:
        errors["_template"] = "This prompt has placeholders without matching variables."
    if errors:
        raise WorkbenchValidationError(errors)

    chunks = []
    total_chars = 0
    cursor = 0
    for match in PLACEHOLDER_RE.finditer(template_body):
        chunks.append(template_body[cursor:match.start()])
        chunks.append(values.get(match.group(1), match.group(0)))
        total_chars += len(chunks[-2]) + len(chunks[-1])
        if total_chars > MAX_GENERATED_CHARS:
            raise WorkbenchValidationError({
                "_template": "The generated preview is too large to display or export."
            })
        cursor = match.end()
    chunks.append(template_body[cursor:])
    if total_chars + len(chunks[-1]) > MAX_GENERATED_CHARS:
        raise WorkbenchValidationError({
            "_template": "The generated preview is too large to display or export."
        })
    generated_text = "".join(chunks)
    character_count, word_count = WorkbenchService.count_text(generated_text)
    return {
        "values": values,
        "generated_text": generated_text,
        "character_count": character_count,
        "word_count": word_count,
    }
