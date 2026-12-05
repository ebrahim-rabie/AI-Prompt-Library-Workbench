"""Prompt variable validation and rendering for the Workbench (FR-12/13)."""

import re

PLACEHOLDER_RE = re.compile(r"\{\{([A-Za-z_][A-Za-z0-9_]*)\}\}")
NUMBER_RE = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)\Z")
MAX_GENERATED_CHARS = 1_000_000


class WorkbenchValidationError(Exception):
    """Invalid Workbench values, mapped by variable name or ``_template``."""

    def __init__(self, errors):
        super().__init__("Invalid Workbench values")
        self.errors = dict(errors)


class WorkbenchService:
    @staticmethod
    def generate(template_body, variables, submitted_values):
        """Validate inputs and render a template without writing to the database.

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
        return {
            "values": values,
            "generated_text": generated_text,
            "character_count": len(generated_text),
            "word_count": len(generated_text.split()),
        }
