"""PromptController - view prompt details (FR-11)."""
from flask import Blueprint, abort, g, render_template

from ..extensions import db
from ..models import Prompt, Review
from ..models.enums import PromptStatus, ReviewStatus

prompt_bp = Blueprint("prompts", __name__, url_prefix="/prompts")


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
