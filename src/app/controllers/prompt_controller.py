"""PromptController - publish drafts and view prompt details (FR-07, FR-11)."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy.exc import SQLAlchemyError

from ..extensions import db
from ..middleware.auth import AuthMiddleware
from ..models import Prompt, Review
from ..models.enums import PromptStatus, ReviewStatus
from ..services.errors import ValidationError
from ..services.prompt_publish_service import PromptPublishService

prompt_bp = Blueprint("prompts", __name__, url_prefix="/prompts")


@prompt_bp.route("/drafts")
@AuthMiddleware.require_login
def my_drafts():
    drafts = (g.user.prompts.filter_by(status=PromptStatus.DRAFT)
              .order_by(Prompt.created_at.desc()).all())
    return render_template("prompts/drafts.html", drafts=drafts)


@prompt_bp.route("/<int:prompt_id>/publish", methods=["GET", "POST"])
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
        return _render_publish(prompt, errors={"database": "Publishing could not be completed. Try again."},
                               status=503)

    if published is None:
        abort(404)
    flash("Prompt published.", "success")
    return redirect(url_for("prompts.details", prompt_id=published.id))


@prompt_bp.route("/<int:prompt_id>")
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


def _render_publish(prompt, errors=None, status=200):
    return render_template("prompts/publish.html", prompt=prompt, version=prompt.latest_version(),
                          errors=errors or {}), status
