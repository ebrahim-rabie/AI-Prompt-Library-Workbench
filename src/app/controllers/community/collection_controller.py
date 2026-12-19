"""CollectionController - manage personal collections (FR-15, UC-14)."""

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from ...middleware.auth import AuthMiddleware
from ...models.enums import PromptStatus
from ...repositories.transaction import PersistenceError
from ...services.collection_service import (
    MAX_COLLECTION_DESCRIPTION_LENGTH,
    MAX_COLLECTION_NAME_LENGTH,
    CollectionService,
)
from ...services.errors import ValidationError
from ...services.prompt_service import PromptService
from .. import PROMPT_URL

collection_bp = Blueprint("collections", __name__, url_prefix="/collections")
MAX_COLLECTION_ID = 2_147_483_647  # PostgreSQL INTEGER maximum
COLLECTION_URL = f"/<int(min=1, max={MAX_COLLECTION_ID}):collection_id>"


def _owned_collection(collection_id):
    collection = CollectionService.get_collection(collection_id)
    if collection is None:
        abort(404)
    AuthMiddleware.check_ownership(collection.user_id)
    return collection


def _render_index(values=None, errors=None, status=200):
    return render_template(
        "community/collections/index.html",
        collections=CollectionService.list_collections(g.user),
        values=values or {},
        errors=errors or {},
        max_name_length=MAX_COLLECTION_NAME_LENGTH,
        max_description_length=MAX_COLLECTION_DESCRIPTION_LENGTH,
    ), status


def _render_detail(collection, name, errors=None, status=200):
    saved_prompts = CollectionService.list_saved_prompts(collection)
    return render_template(
        "community/collections/detail.html",
        collection=collection,
        saved_prompts=saved_prompts,
        name=name,
        errors=errors or {},
        max_name_length=MAX_COLLECTION_NAME_LENGTH,
    ), status


@collection_bp.route("", methods=["GET", "POST"])
@AuthMiddleware.require_login
def index():
    if request.method != "POST":
        return _render_index()

    values = {"name": request.form.get("name", ""), "description": request.form.get("description", "")}
    try:
        collection = CollectionService.create(g.user, **values)
    except ValidationError as exc:
        return _render_index(values, exc.errors, status=400)
    except PersistenceError:
        abort(503)

    flash("Collection created.", "success")
    return redirect(url_for("collections.detail", collection_id=collection.id))


@collection_bp.get(COLLECTION_URL)
@AuthMiddleware.require_login
def detail(collection_id):
    collection = _owned_collection(collection_id)
    return _render_detail(collection, collection.name)


@collection_bp.post(f"{COLLECTION_URL}/rename")
@AuthMiddleware.require_login
def rename(collection_id):
    collection = _owned_collection(collection_id)
    if collection.is_default:
        abort(403)
    if request.form.get("confirm") != "yes":
        abort(400)

    name = request.form.get("name", "")
    try:
        CollectionService.rename(collection, name)
    except ValidationError as exc:
        if "collection" in exc.errors:
            flash(exc.errors["collection"], "error")
            return redirect(url_for("collections.index"))
        return _render_detail(collection, name, exc.errors, status=400)
    except PersistenceError:
        abort(503)

    flash("Collection renamed.", "success")
    return redirect(url_for("collections.detail", collection_id=collection_id))


@collection_bp.route(f"{COLLECTION_URL}/delete", methods=["GET", "POST"])
@AuthMiddleware.require_login
def delete(collection_id):
    collection = _owned_collection(collection_id)
    if collection.is_default:
        abort(403)
    if request.method != "POST":
        return render_template("community/collections/confirm_delete.html", collection=collection)
    if request.form.get("confirm") != "yes":
        abort(400)

    try:
        CollectionService.delete(collection)
    except ValidationError as exc:
        flash(exc.errors["collection"], "error")
    except PersistenceError:
        abort(503)
    else:
        flash("Collection deleted.", "success")
    return redirect(url_for("collections.index"))


@collection_bp.post(f"{PROMPT_URL}/add")
@AuthMiddleware.require_login
def add_prompt(prompt_id):
    collection_id = request.form.get("collection_id", type=int)
    if collection_id is None or not 1 <= collection_id <= MAX_COLLECTION_ID:
        abort(400)
    collection = _owned_collection(collection_id)
    prompt = PromptService.get_prompt(prompt_id)
    if prompt is None or prompt.status != PromptStatus.PUBLISHED:
        abort(404)

    try:
        CollectionService.add_prompt(collection, prompt)
    except ValidationError as exc:
        flash(exc.errors.get("prompt") or exc.errors["status"], "error")
    except PersistenceError:
        abort(503)
    else:
        flash("Prompt added to collection.", "success")
    return redirect(url_for("search.view_details", prompt_id=prompt_id))


@collection_bp.post(f"{COLLECTION_URL}{PROMPT_URL}/remove")
@AuthMiddleware.require_login
def remove_prompt(collection_id, prompt_id):
    collection = _owned_collection(collection_id)
    try:
        CollectionService.remove_prompt(collection, prompt_id)
    except ValidationError as exc:
        flash(exc.errors["prompt"], "error")
    except PersistenceError:
        abort(503)
    else:
        flash("Prompt removed from collection.", "success")
    return redirect(url_for("collections.detail", collection_id=collection_id))
