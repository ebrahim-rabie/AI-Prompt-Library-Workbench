"""Draft editor routes (FR-04, FR-05, UC-07)."""

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from ..extensions import db
from ..middleware.auth import AuthMiddleware
from ..models import Prompt, Tag
from ..models.enums import PromptStatus, TargetModel, VarType
from ..models.validators import PLACEHOLDER_RE, extract_variable_names
from ..services.errors import ValidationError
from ..services.prompt_service import MAX_VARIABLES, PromptService

prompt_bp = Blueprint("prompts", __name__, url_prefix="/prompts")
MAX_PROMPT_ID = 2_147_483_647  # PostgreSQL INTEGER maximum


def _read_form():
    template_body = request.form.get("template_body", "")
    variables = {}
    for name in extract_variable_names(template_body)[:MAX_VARIABLES]:
        prefix = f"variables[{name}]"
        if f"{prefix}[label]" in request.form:
            variables[name] = {
                "label": request.form[f"{prefix}[label]"],
                "data_type": request.form.get(f"{prefix}[data_type]", VarType.TEXT),
                "default_value": request.form.get(f"{prefix}[default_value]", ""),
                "is_required": request.form.get(f"{prefix}[is_required]") == "1",
            }
    return {
        "title": request.form.get("title", ""),
        "description": request.form.get("description", ""),
        "target_model": request.form.get("target_model", ""),
        "template_body": template_body,
        "tag_ids": request.form.getlist("tag_ids"),
        "variables": variables,
    }


def _render_editor(heading, values=None, errors=None, status=200):
    tags = db.session.scalars(db.select(Tag).order_by(Tag.name)).all()
    values = values or {}
    variable_names = extract_variable_names(values.get("template_body", ""))[:MAX_VARIABLES]
    return render_template(
        "prompts/editor.html",
        heading=heading,
        values=values,
        errors=errors or {},
        target_models=TargetModel.ALL,
        tags=tags,
        variable_names=variable_names,
        variable_types=((VarType.TEXT, "Text"), (VarType.LONG_TEXT, "Long Text"), (VarType.NUMBER, "Number")),
        max_variables=MAX_VARIABLES,
        placeholder_pattern=PLACEHOLDER_RE.pattern,
    ), status


@prompt_bp.route("/new", methods=["GET", "POST"])
@AuthMiddleware.require_login
def new_draft():
    if request.method != "POST":
        return _render_editor("New Prompt")

    values = _read_form()
    try:
        draft = PromptService.create_draft(g.user, **values)
    except ValidationError as exc:
        return _render_editor("New Prompt", values, exc.errors, status=400)

    flash("Draft saved.", "success")
    return redirect(url_for("prompts.edit_draft", prompt_id=draft.id))


@prompt_bp.route(f"/<int(min=1, max={MAX_PROMPT_ID}):prompt_id>/edit", methods=["GET", "POST"])
@AuthMiddleware.require_login
def edit_draft(prompt_id):
    draft = db.get_or_404(Prompt, prompt_id)
    AuthMiddleware.check_ownership(draft.owner_id)
    if draft.status != PromptStatus.DRAFT:
        abort(404)

    if request.method != "POST":
        version = draft.latest_version()
        return _render_editor("Edit Draft", {
            "title": draft.title,
            "description": draft.description,
            "target_model": draft.target_model,
            "template_body": version.template_body if version else "",
            "tag_ids": [str(tag.id) for tag in draft.tags],
            "variables": {variable.name: variable for variable in version.variables} if version else {},
        })

    values = _read_form()
    try:
        PromptService.update_draft(draft, **values)
    except ValidationError as exc:
        return _render_editor("Edit Draft", values, exc.errors, status=400)

    flash("Draft saved.", "success")
    return redirect(url_for("prompts.edit_draft", prompt_id=draft.id))
