"""Public, read-only Workbench endpoints (FR-12/13)."""

import io
import json
from flask import Blueprint, jsonify, request, send_file
from werkzeug.utils import secure_filename

from ..models import Prompt, PromptVersion
from ..models.enums import PromptStatus
from ..services.workbench_service import WorkbenchService, WorkbenchValidationError

workbench_bp = Blueprint("workbench", __name__)

EXPORT_TYPES = {
    "txt": "text/plain; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
    "json": "application/json; charset=utf-8",
}


def _published_prompt(prompt_id):
    prompt = Prompt.query.filter_by(id=prompt_id, status=PromptStatus.PUBLISHED).first()
    if prompt is None:
        return None, None
    version = PromptVersion.query.filter_by(prompt_id=prompt.id).order_by(
        PromptVersion.version_number.desc()
    ).first()
    if version is None:
        return None, None
    return prompt, version


def _render_request(prompt_id):
    prompt, version = _published_prompt(prompt_id)
    if prompt is None:
        return None, None, None, (jsonify(error="Prompt not available."), 404)

    submitted = request.get_json(silent=True)
    if submitted is None:
        return prompt, version, None, (jsonify(error="Send the variable values as a JSON object."), 400)
    try:
        result = WorkbenchService.generate(version.template_body, version.variables, submitted)
    except WorkbenchValidationError as exc:
        return prompt, version, None, (jsonify(errors=exc.errors), 400)
    return prompt, version, result, None


@workbench_bp.post("/prompts/<int:prompt_id>/workbench/preview")
def preview(prompt_id):
    """Validate submitted values and return a non-persistent preview as JSON."""
    prompt, version, result, error = _render_request(prompt_id)
    if error:
        return error
    return jsonify(
        title=prompt.title,
        version_number=version.version_number,
        values=result["values"],
        generated_text=result["generated_text"],
        character_count=result["character_count"],
        word_count=result["word_count"],
    )


@workbench_bp.post("/prompts/<int:prompt_id>/workbench/export/<export_format>")
def export_result(prompt_id, export_format):
    """Return a generated text or JSON attachment; never persist the values."""
    if export_format not in EXPORT_TYPES:
        return jsonify(error="Choose txt, md, or json as the export format."), 400

    prompt, version, result, error = _render_request(prompt_id)
    if error:
        return error

    if export_format == "json":
        payload = {
            "title": prompt.title,
            "version_number": version.version_number,
            "values": result["values"],
            "generated_text": result["generated_text"],
        }
        content = json.dumps(payload, ensure_ascii=False, indent=2)
    else:
        content = result["generated_text"]

    safe_title = secure_filename(prompt.title) or f"prompt-{prompt.id}"
    filename = f"{safe_title}-v{version.version_number}.{export_format}"
    mimetype = EXPORT_TYPES[export_format]
    return send_file(io.BytesIO(content.encode("utf-8")), mimetype=mimetype,
                     as_attachment=True, download_name=filename, max_age=0)
