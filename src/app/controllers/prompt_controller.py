"""Prompt routes: draft editor, My Prompts, publishing, and details (FR-04 to FR-07, FR-11, UC-07)."""

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy.exc import SQLAlchemyError

from ..extensions import db
from ..middleware.auth import AuthMiddleware
from ..models import Prompt, Review, Tag
from ..models.enums import PromptStatus, ReviewStatus, TargetModel, VarType
from ..models.validators import PLACEHOLDER_RE, extract_variable_names
from ..services.errors import ValidationError
from ..services.prompt_publish_service import PromptPublishService
from ..services.prompt_service import MAX_VARIABLES, PromptService

prompt_bp = Blueprint("prompts", __name__)
MAX_PROMPT_ID = 2_147_483_647  # PostgreSQL INTEGER maximum
PROMPT_URL = f"/prompts/<int(min=1, max={MAX_PROMPT_ID}):prompt_id>"
MY_PROMPTS_TABS = {
    "drafts": PromptStatus.DRAFT,
    "published": PromptStatus.PUBLISHED,
    "archived": PromptStatus.ARCHIVED,
}


def _owned_prompt(prompt_id):
    prompt = db.get_or_404(Prompt, prompt_id)
    AuthMiddleware.check_ownership(prompt.owner_id)
    return prompt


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


def _render_publish(prompt, errors=None, status=200):
    return render_template(
        "prompts/publish.html",
        prompt=prompt,
        version=prompt.latest_version(),
        errors=errors or {},
    ), status


@prompt_bp.get("/my-prompts")
@AuthMiddleware.require_login
def my_prompts():
    tab = request.args.get("tab", "drafts")
    if tab not in MY_PROMPTS_TABS:
        abort(404)

    prompts = db.session.scalars(
        db.select(Prompt)
        .where(Prompt.owner_id == g.user.id, Prompt.status == MY_PROMPTS_TABS[tab])
        .order_by(Prompt.created_at.desc(), Prompt.id.desc())
    ).all()
    return render_template("prompts/my_prompts.html", prompts=prompts, tab=tab, tabs=MY_PROMPTS_TABS)


@prompt_bp.route("/prompts/new", methods=["GET", "POST"])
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


@prompt_bp.route(f"{PROMPT_URL}/edit", methods=["GET", "POST"])
@AuthMiddleware.require_login
def edit_draft(prompt_id):
    draft = _owned_prompt(prompt_id)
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


@prompt_bp.route(f"{PROMPT_URL}/delete", methods=["GET", "POST"])
@AuthMiddleware.require_login
def delete_draft(prompt_id):
    draft = _owned_prompt(prompt_id)
    if draft.status != PromptStatus.DRAFT:
        abort(404)
    if request.method != "POST":
        return render_template("prompts/delete_draft.html", draft=draft)
    if request.form.get("confirm") != "yes":
        abort(400)

    try:
        PromptService.delete_draft(draft)
    except ValidationError as exc:
        flash(exc.errors["status"], "error")
    else:
        flash("Draft deleted.", "success")
    return redirect(url_for("prompts.my_prompts"))


@prompt_bp.post(f"{PROMPT_URL}/<any(archive,restore):action>")
@AuthMiddleware.require_login
def change_status(prompt_id, action):
    prompt = _owned_prompt(prompt_id)
    if action == "archive":
        change = PromptService.archive_prompt
        old_tab, new_tab = "published", "archived"
        message = "Prompt archived."
    else:
        change = PromptService.restore_prompt
        old_tab, new_tab = "archived", "published"
        message = "Prompt restored."

    try:
        change(prompt)
    except ValidationError as exc:
        flash(exc.errors["status"], "error")
        return redirect(url_for("prompts.my_prompts", tab=old_tab))

    flash(message, "success")
    return redirect(url_for("prompts.my_prompts", tab=new_tab))


@prompt_bp.route("/prompts/drafts")
@AuthMiddleware.require_login
def my_drafts():
    drafts = (g.user.prompts.filter_by(status=PromptStatus.DRAFT)
              .order_by(Prompt.created_at.desc()).all())
    return render_template("prompts/drafts.html", drafts=drafts)


@prompt_bp.route("/prompts/<int:prompt_id>/publish", methods=["GET", "POST"])
@AuthMiddleware.require_login
def publish_draft(prompt_id):
    prompt = db.session.get(Prompt, prompt_id)
    if prompt is None:
        abort(404)
    AuthMiddleware.check_ownership(prompt.owner_id)
    if prompt.status != PromptStatus.DRAFT:
        abort(404)

    if request.method == "GET":
        return _render_publish(prompt)
    try:
        published = PromptPublishService.publish(prompt.id, g.user.id)
    except ValidationError as exc:
        return _render_publish(prompt, errors=exc.errors, status=400)
    except SQLAlchemyError:
        db.session.rollback()
        return _render_publish(
            prompt,
            errors={"database": "Publishing could not be completed. Try again."},
            status=503,
        )

    if published is None:
        abort(404)
    flash("Prompt published.", "success")
    return redirect(url_for("prompts.details", prompt_id=published.id))


@prompt_bp.route("/prompts/<int:prompt_id>")
def details(prompt_id):
    prompt = db.session.get(Prompt, prompt_id)
    if prompt is None:
        abort(404)
    viewer = g.get("user")
    is_owner = viewer is not None and viewer.id == prompt.owner_id
    if prompt.status != PromptStatus.PUBLISHED and not is_owner:
        return render_template("prompts/details.html", unavailable=True), 200

    version = prompt.latest_version()
    reviews = (
        Review.query.filter_by(prompt_id=prompt.id, status=ReviewStatus.VISIBLE)
        .order_by(Review.created_at.desc())
        .all()
    )
    return render_template(
        "prompts/details.html",
        prompt=prompt,
        version=version,
        reviews=reviews,
        is_owner=is_owner,
        unavailable=False,
    )