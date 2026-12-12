"""CollectionController - manage personal collections (FR-15, UC-14)."""

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy.exc import SQLAlchemyError

from ..middleware.auth import AuthMiddleware
from ..services.collection_service import (
    MAX_COLLECTION_DESCRIPTION_LENGTH,
    MAX_COLLECTION_NAME_LENGTH,
    CollectionService,
)
from ..services.errors import ValidationError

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
        "collections/index.html",
        collections=CollectionService.list_collections(g.user),
        values=values or {},
        errors=errors or {},
        max_name_length=MAX_COLLECTION_NAME_LENGTH,
        max_description_length=MAX_COLLECTION_DESCRIPTION_LENGTH,
    ), status


def _render_detail(collection, name, errors=None, status=200):
    return render_template(
        "collections/detail.html",
        collection=collection,
        prompt_count=collection.prompts.count(),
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
    except SQLAlchemyError:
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
    except SQLAlchemyError:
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
        return render_template("collections/confirm_delete.html", collection=collection)
    if request.form.get("confirm") != "yes":
        abort(400)

    try:
        CollectionService.delete(collection)
    except ValidationError as exc:
        flash(exc.errors["collection"], "error")
    except SQLAlchemyError:
        abort(503)
    else:
        flash("Collection deleted.", "success")
    return redirect(url_for("collections.index"))
