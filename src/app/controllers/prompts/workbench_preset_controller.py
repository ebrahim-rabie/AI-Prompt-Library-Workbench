"""WorkbenchPresetController - JSON CRUD endpoints for saved Workbench presets (Bonus FR-22)."""

from flask import Blueprint, abort, g, jsonify, request

from ...middleware.auth import AuthMiddleware
from ...services.errors import PromptNotAvailable, ValidationError
from ...services.workbench_preset_service import PresetOwnershipError, WorkbenchPresetService
from .. import MAX_PROMPT_ID, PROMPT_URL

workbench_preset_bp = Blueprint("workbench_presets", __name__)
PRESET_ID_URL = f"{PROMPT_URL}/workbench/presets/<int(min=1, max={MAX_PROMPT_ID}):preset_id>"


@workbench_preset_bp.get(f"{PROMPT_URL}/workbench/presets")
@AuthMiddleware.require_login
def list_presets(prompt_id):
    """List the signed-in user's saved presets for a published prompt."""
    try:
        presets = WorkbenchPresetService.list_presets(g.user, prompt_id)
    except PromptNotAvailable:
        return jsonify(error="Prompt not available."), 404
    return jsonify(presets=[preset.to_dict() for preset in presets])


@workbench_preset_bp.post(f"{PROMPT_URL}/workbench/presets")
@AuthMiddleware.require_login
def save_preset(prompt_id):
    """Save a new named preset for the signed-in user."""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="Send a JSON object with name and values."), 400
    try:
        preset = WorkbenchPresetService.save_preset(
            g.user,
            prompt_id,
            name=body.get("name", ""),
            values=body.get("values"),
        )
    except PromptNotAvailable:
        return jsonify(error="Prompt not available."), 404
    except ValidationError as exc:
        return jsonify(errors=exc.errors), 400
    return jsonify(preset=preset.to_dict()), 201


@workbench_preset_bp.delete(PRESET_ID_URL)
@AuthMiddleware.require_login
def delete_preset(prompt_id, preset_id):
    """Delete one of the signed-in user's saved presets."""
    try:
        deleted = WorkbenchPresetService.delete_preset(g.user, prompt_id, preset_id)
    except PresetOwnershipError:
        abort(403)
    if deleted is None:
        return jsonify(error="Preset not found."), 404
    return jsonify(deleted=True)
