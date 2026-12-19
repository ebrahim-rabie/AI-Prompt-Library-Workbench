"""VersionController - published edits, history, rollback and comparison (FR-08, FR-21)."""

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from ...middleware.auth import AuthMiddleware
from ...models.enums import PromptStatus
from ...services.errors import PersistenceError, ValidationError
from ...services.version_service import VersionService
from .. import PROMPT_URL
from .prompt_controller import _owned_prompt, _read_form, _render_editor, _saved_values

version_bp = Blueprint("versions", __name__)
VERSION_URL = f"{PROMPT_URL}/versions/<int(min=1):version_number>"


def _owned_published_prompt(prompt_id):
    prompt = _owned_prompt(prompt_id)
    if prompt.status != PromptStatus.PUBLISHED:
        abort(404)
    return prompt


@version_bp.route(f"{PROMPT_URL}/versions/new", methods=["GET", "POST"])
@AuthMiddleware.require_login
def create_version(prompt_id):
    prompt = _owned_published_prompt(prompt_id)
    if request.method != "POST":
        return _render_editor(values=_saved_values(prompt), version_prompt=prompt)

    values = _read_form()
    values["change_note"] = request.form.get("change_note", "")
    try:
        version = VersionService.create_version(prompt, **values)
    except ValidationError as exc:
        status = 409 if "status" in exc.errors else 400
        return _render_editor(values=values, errors=exc.errors, status=status, version_prompt=prompt)
    except PersistenceError:
        abort(503)

    flash(f"Version {version.version_number} saved.", "success")
    return redirect(url_for("search.view_details", prompt_id=prompt_id))


@version_bp.get(f"{PROMPT_URL}/versions", defaults={"version_number": None})
@version_bp.get(VERSION_URL)
@AuthMiddleware.require_login
def history(prompt_id, version_number):
    prompt = _owned_published_prompt(prompt_id)
    versions = VersionService.get_history(prompt)
    latest = versions[0] if versions else None
    selected = latest
    if version_number is not None:
        selected = VersionService.get_version(prompt, version_number)
        if selected is None:
            abort(404)
    return render_template("prompts/version_history.html", prompt=prompt, versions=versions,
                           latest=latest, selected=selected)


@version_bp.get(f"{PROMPT_URL}/versions/compare")
@AuthMiddleware.require_login
def compare(prompt_id):
    prompt = _owned_published_prompt(prompt_id)
    from_number = request.args.get("from", type=int)
    to_number = request.args.get("to", type=int)
    versions = VersionService.get_history(prompt)
    try:
        comparison = VersionService.compare_versions(prompt, from_number, to_number)
    except ValidationError as exc:
        return render_template(
            "prompts/version_compare.html", prompt=prompt, versions=versions,
            from_number=from_number, to_number=to_number, error=exc.errors["versions"],
        ), 400
    if comparison is None:
        abort(404)
    return render_template(
        "prompts/version_compare.html", prompt=prompt, versions=versions,
        from_number=from_number, to_number=to_number, **comparison,
    )


@version_bp.post(f"{VERSION_URL}/rollback")
@AuthMiddleware.require_login
def rollback(prompt_id, version_number):
    prompt = _owned_published_prompt(prompt_id)
    if VersionService.get_version(prompt, version_number) is None:
        abort(404)
    if request.form.get("confirm") != "yes":
        abort(400)

    try:
        restored = VersionService.rollback_to(prompt, version_number)
    except ValidationError as exc:
        message = exc.errors.get("status") or exc.errors["version"]
        flash(message, "error")
        if "status" in exc.errors:
            return redirect(url_for("search.view_details", prompt_id=prompt_id))
    except PersistenceError:
        abort(503)
    else:
        flash(f"Version {version_number} was copied to version {restored.version_number}.", "success")
    return redirect(url_for("versions.history", prompt_id=prompt_id))
