"""PromptController (Design Figure 3) - My Prompts, the draft editor and publishing.

FR-04 to FR-07; Design Figures 5 and 6. The prompt details page is SearchController.view_details().
"""

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from ...middleware.auth import AuthMiddleware
from ...repositories.transaction import PersistenceError
from ...models.enums import PromptStatus, TargetModel, VarType
from ...models.validators import PLACEHOLDER_RE, extract_variable_names
from ...services.errors import ValidationError
from ...services.prompt_service import MAX_VARIABLES, NOT_A_DRAFT, PromptService
from ...services.tag_service import TagService
from ...services.version_service import MAX_CHANGE_NOTE_LENGTH, VersionService
from .. import PROMPT_URL

prompt_bp = Blueprint("prompts", __name__)
MY_PROMPTS_TABS = {
    "drafts": PromptStatus.DRAFT,
    "published": PromptStatus.PUBLISHED,
    "archived": PromptStatus.ARCHIVED,
}


def _owned_prompt(prompt_id):
    prompt = PromptService.get_prompt(prompt_id)
    if prompt is None:
        abort(404)
    AuthMiddleware.check_ownership(prompt.owner_id)
    return prompt


def _owned_draft(prompt_id):
    draft = _owned_prompt(prompt_id)
    if draft.status != PromptStatus.DRAFT:
        abort(404)
    return draft


def _no_longer_draft(prompt_id, message):
    """Another request changed the draft's status first: show the prompt as it is now."""
    flash(message, "error")
    return redirect(url_for("search.view_details", prompt_id=prompt_id))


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


def _saved_values(prompt):
    """Fill the editor from a prompt and its latest saved version."""
    version = prompt.latest_version()
    return {
        "title": prompt.title,
        "description": prompt.description,
        "target_model": prompt.target_model,
        "template_body": version.template_body if version else "",
        "tag_ids": [str(tag.id) for tag in prompt.tags],
        "variables": {variable.name: variable for variable in version.variables} if version else {},
    }


def _render_editor(draft=None, values=None, errors=None, status=200, *, version_prompt=None):
    """Render the shared editor for a new draft, saved draft, or published edit."""
    values = values or {}
    variable_names = extract_variable_names(values.get("template_body", ""))[:MAX_VARIABLES]
    heading = "Edit Published Prompt" if version_prompt is not None else ("Edit Draft" if draft else "New Prompt")
    return render_template(
        "prompts/editor.html",
        heading=heading,
        draft=draft,
        version_prompt=version_prompt,
        max_change_note_length=MAX_CHANGE_NOTE_LENGTH,
        values=values,
        errors=errors or {},
        target_models=TargetModel.ALL,
        tags=TagService.list_all(),
        variable_names=variable_names,
        variable_types=((VarType.TEXT, "Text"), (VarType.LONG_TEXT, "Long Text"), (VarType.NUMBER, "Number")),
        max_variables=MAX_VARIABLES,
        placeholder_pattern=PLACEHOLDER_RE.pattern,
    ), status


@prompt_bp.get("/my-prompts")
@AuthMiddleware.require_login
def list_my_prompts():
    tab = request.args.get("tab", "drafts")
    if tab not in MY_PROMPTS_TABS:
        abort(404)

    prompts = PromptService.list_my_prompts(g.user, MY_PROMPTS_TABS[tab])
    return render_template("prompts/my_prompts.html", prompts=prompts, tab=tab, tabs=MY_PROMPTS_TABS)


@prompt_bp.route("/prompts/new", methods=["GET", "POST"], defaults={"prompt_id": None})
@prompt_bp.route(f"{PROMPT_URL}/edit", methods=["GET", "POST"])
@AuthMiddleware.require_login
def save_draft(prompt_id):
    """Create a draft (no ID yet) or save the owner's draft (Design Figure 5)."""
    draft = _owned_draft(prompt_id) if prompt_id is not None else None
    if request.method != "POST":
        return _render_editor(draft, _saved_values(draft) if draft else None)

    values = _read_form()
    try:
        if draft is None:
            draft = PromptService.create_draft(g.user, **values)
        else:
            PromptService.update_draft(draft, **values)
    except ValidationError as exc:
        if draft is not None and "status" in exc.errors:
            return _no_longer_draft(draft.id, exc.errors["status"])
        return _render_editor(draft, values, exc.errors, status=400)

    flash("Draft saved.", "success")
    return redirect(url_for("prompts.save_draft", prompt_id=draft.id))


@prompt_bp.route(f"{PROMPT_URL}/delete", methods=["GET", "POST"])
@AuthMiddleware.require_login
def delete_draft(prompt_id):
    draft = _owned_draft(prompt_id)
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
    return redirect(url_for("prompts.list_my_prompts"))


@prompt_bp.post(f"{PROMPT_URL}/publish")
@AuthMiddleware.require_login
def publish(prompt_id):
    """Publish the owner's draft after VersionService checks it (Design Figure 6).

    From the editor the open form is saved first; from My Prompts or the details
    page the saved draft is published as it is. All problems are shown in the editor.
    """
    draft = _owned_draft(prompt_id)
    if "template_body" in request.form:
        values = _read_form()
        try:
            PromptService.update_draft(draft, **values)
        except ValidationError as exc:
            if "status" in exc.errors:
                return _no_longer_draft(prompt_id, exc.errors["status"])
            # The form could not be saved; list the publish problems with the save errors.
            errors = {**VersionService.publish_problems_in_form(values), **exc.errors}
            return _render_editor(draft, values, errors, status=400)
        except PersistenceError:
            return _publish_failed(prompt_id)

    try:
        draft = PromptService.lock_draft(prompt_id, g.user)
        if draft is None:
            return _no_longer_draft(prompt_id, NOT_A_DRAFT)
        VersionService.validate_for_publish(draft)
        PromptService.publish(draft)
    except ValidationError as exc:
        if "status" in exc.errors:
            return _no_longer_draft(prompt_id, exc.errors["status"])
        values = _saved_values(draft)
        PromptService.release_lock()
        return _render_editor(draft, values, exc.errors, status=400)
    except PersistenceError:
        return _publish_failed(prompt_id)

    flash("Prompt published.", "success")
    return redirect(url_for("search.view_details", prompt_id=draft.id))


def _publish_failed(prompt_id):
    """A database error stopped the save or the publish: show the draft again with a 503."""
    PromptService.release_lock()
    try:
        draft = PromptService.get_prompt(prompt_id)
    except PersistenceError:
        abort(503)  # the database is still unavailable
    if draft is None:
        abort(404)
    if draft.status != PromptStatus.DRAFT:
        return _no_longer_draft(prompt_id, NOT_A_DRAFT)
    errors = {"database": "Publishing could not be completed. Try again."}
    return _render_editor(draft, _saved_values(draft), errors, status=503)


@prompt_bp.post(f"{PROMPT_URL}/archive")
@AuthMiddleware.require_login
def archive(prompt_id):
    """Remove a published prompt from the search; forks and collections keep it."""
    return _change_status(prompt_id, PromptService.archive, "published", "archived", "Prompt archived.")


@prompt_bp.post(f"{PROMPT_URL}/restore")
@AuthMiddleware.require_login
def restore(prompt_id):
    """Publish an archived prompt again."""
    return _change_status(prompt_id, PromptService.restore, "archived", "published", "Prompt restored.")


def _change_status(prompt_id, change, old_tab, new_tab, message):
    prompt = _owned_prompt(prompt_id)
    try:
        change(prompt)
    except ValidationError as exc:
        flash(exc.errors["status"], "error")
        return redirect(url_for("prompts.list_my_prompts", tab=old_tab))

    flash(message, "success")
    return redirect(url_for("prompts.list_my_prompts", tab=new_tab))
