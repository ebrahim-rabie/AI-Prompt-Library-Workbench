"""VersionController - save published edits (FR-08, UC-10)."""

from flask import Blueprint, abort, flash, redirect, request, url_for
from sqlalchemy.exc import SQLAlchemyError

from ..middleware.auth import AuthMiddleware
from ..models.enums import PromptStatus
from ..services.errors import ValidationError
from ..services.version_service import VersionService
from . import PROMPT_URL
from .prompt_controller import _owned_prompt, _read_form, _render_editor, _saved_values

version_bp = Blueprint("versions", __name__)


@version_bp.route(f"{PROMPT_URL}/versions/new", methods=["GET", "POST"])
@AuthMiddleware.require_login
def create_version(prompt_id):
    prompt = _owned_prompt(prompt_id)
    if prompt.status != PromptStatus.PUBLISHED:
        abort(404)
    if request.method != "POST":
        return _render_editor(values=_saved_values(prompt), version_prompt=prompt)

    values = _read_form()
    values["change_note"] = request.form.get("change_note", "")
    try:
        version = VersionService.create_version(prompt, **values)
    except ValidationError as exc:
        status = 409 if "status" in exc.errors else 400
        return _render_editor(values=values, errors=exc.errors, status=status, version_prompt=prompt)
    except SQLAlchemyError:
        abort(503)

    flash(f"Version {version.version_number} saved.", "success")
    return redirect(url_for("search.view_details", prompt_id=prompt_id))
