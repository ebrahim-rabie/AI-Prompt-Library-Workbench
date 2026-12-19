"""WorkbenchController (Design Figure 3) - public, read-only Workbench (FR-12, FR-13; Design Figure 8).

The controller only passes data: WorkbenchService checks the values, replaces the
placeholders and formats the exports. Nothing is saved.
"""

import io

from flask import Blueprint, jsonify, request, send_file

from ...services.workbench_service import WorkbenchService, WorkbenchValidationError
from .. import PROMPT_URL

workbench_bp = Blueprint("workbench", __name__)


def _not_available():
    return jsonify(error="Prompt not available."), 404


def _submitted_inputs():
    """The JSON object of variable values, or None when the body is not JSON."""
    return request.get_json(silent=True)


@workbench_bp.get(f"{PROMPT_URL}/workbench")
def show_inputs(prompt_id):
    """One input definition per variable, with its default value."""
    version = WorkbenchService.published_version(prompt_id)
    if version is None:
        return _not_available()
    return jsonify(
        title=version.prompt.title,
        version_number=version.version_number,
        inputs=WorkbenchService.build_inputs(version),
    )


@workbench_bp.post(f"{PROMPT_URL}/workbench/preview")
def generate_preview(prompt_id):
    """Validate the submitted values and return a preview that is not saved."""
    version = WorkbenchService.published_version(prompt_id)
    if version is None:
        return _not_available()
    inputs = _submitted_inputs()
    if inputs is None:
        return jsonify(error="Send the variable values as a JSON object."), 400
    try:
        result = WorkbenchService.generate_preview(version, inputs)
    except WorkbenchValidationError as exc:
        return jsonify(errors=exc.errors), 400

    return jsonify(title=version.prompt.title, version_number=version.version_number, **result)


@workbench_bp.post(f"{PROMPT_URL}/workbench/export/<export_format>")
def export_result(prompt_id, export_format):
    """Return the generated text as a txt, md or json download."""
    if export_format not in WorkbenchService.EXPORT_FORMATS:
        return jsonify(error="Choose txt, md, or json as the export format."), 400
    version = WorkbenchService.published_version(prompt_id)
    if version is None:
        return _not_available()
    inputs = _submitted_inputs()
    if inputs is None:
        return jsonify(error="Send the variable values as a JSON object."), 400
    try:
        payload = WorkbenchService.export(version, inputs, export_format)
    except WorkbenchValidationError as exc:
        return jsonify(errors=exc.errors), 400

    return send_file(io.BytesIO(payload.content), mimetype=payload.mimetype,
                     as_attachment=True, download_name=payload.filename, max_age=0)
