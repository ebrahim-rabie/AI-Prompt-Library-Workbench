"""TagController - listTags(), addTag(), renameTag(), deleteTag() (Design Figure 3; FR-20; UC-11).

Every route is for administrators only: 401 when signed out, 403 for other users (NFR-02b).
"""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from ...middleware.auth import AuthMiddleware
from ...models.enums import TagCategory
from ...models.validators import TAG_NAME_MAX
from ...services.errors import ValidationError
from ...services.tag_service import TagService
from .. import MAX_PROMPT_ID

tag_bp = Blueprint("tags", __name__, url_prefix="/admin/tags")


def _render(add_values=None, add_errors=None, rename_id=None, rename_value=None, rename_error=None,
            status=200):
    return render_template(
        "admin/tags.html",
        tags=TagService.list_all(),
        usage=TagService.usage_counts(),
        categories=TagCategory.ALL,
        name_max=TAG_NAME_MAX,
        add_values=add_values or {"name": "", "category": TagCategory.DOMAIN},
        add_errors=add_errors or {},
        rename_id=rename_id,
        rename_value=rename_value,
        rename_error=rename_error,
    ), status


@tag_bp.route("", methods=["GET"])
@AuthMiddleware.require_admin
def list_tags():
    return _render()


@tag_bp.route("", methods=["POST"])
@AuthMiddleware.require_admin
def add_tag():
    values = {"name": request.form.get("name", ""), "category": request.form.get("category", "")}
    try:
        tag = TagService.add(values["name"], values["category"])
    except ValidationError as exc:
        return _render(add_values=values, add_errors=exc.errors, status=400)

    flash(f"Tag '{tag.name}' added.", "success")
    return redirect(url_for("tags.list_tags"))


@tag_bp.route(f"/<int(min=1, max={MAX_PROMPT_ID}):tag_id>/rename", methods=["POST"])
@AuthMiddleware.require_admin
def rename_tag(tag_id):
    new_name = request.form.get("name", "")
    try:
        tag = TagService.rename(tag_id, new_name)
    except ValidationError as exc:
        return _render(rename_id=tag_id, rename_value=new_name, rename_error=exc.errors["name"], status=400)
    if tag is None:
        abort(404)

    flash(f"Tag renamed to '{tag.name}'.", "success")
    return redirect(url_for("tags.list_tags"))


@tag_bp.route(f"/<int(min=1, max={MAX_PROMPT_ID}):tag_id>/delete", methods=["GET", "POST"])
@AuthMiddleware.require_admin
def delete_tag(tag_id):
    tag = TagService.get(tag_id)
    if tag is None:
        abort(404)
    if request.method == "GET":
        return render_template("admin/delete_tag.html", tag=tag)
    if request.form.get("confirm") != "yes":
        return redirect(url_for("tags.delete_tag", tag_id=tag_id))

    name = tag.name
    try:
        deleted = TagService.delete_if_unused(tag_id)
    except ValidationError as exc:
        flash(exc.errors["tag"], "error")
        return redirect(url_for("tags.list_tags"))
    if deleted is None:  # another admin deleted it after the page loaded
        abort(404)

    flash(f"Tag '{name}' deleted.", "success")
    return redirect(url_for("tags.list_tags"))
