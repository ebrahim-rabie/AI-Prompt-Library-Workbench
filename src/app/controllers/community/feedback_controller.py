"""Routes for prompt ratings and reviews."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from ...middleware.auth import AuthMiddleware
from ...services.errors import ForbiddenActionError, PromptNotAvailable, ValidationError
from ...services.feedback_service import FeedbackService
from .. import PROMPT_URL, REVIEW_URL
from ..discovery.search_controller import render_prompt_details

feedback_bp = Blueprint("feedback", __name__)


def _unavailable():
    return render_template("discovery/prompt_detail.html", unavailable=True), 404


def _owned_review(review_id):
    review = FeedbackService.get_review(review_id)
    if review is None:
        abort(404)
    AuthMiddleware.check_ownership(review.user_id)
    return review


@feedback_bp.post(f"{PROMPT_URL}/rate")
@AuthMiddleware.require_login
def rate(prompt_id):
    try:
        rating, created = FeedbackService.rate(g.user, prompt_id, request.form.get("value"))
    except PromptNotAvailable:
        return _unavailable()
    except ForbiddenActionError:
        abort(403)
    except ValidationError as exc:
        return render_prompt_details(
            prompt_id,
            rating_error=exc.errors.get("value"),
            status=400,
        )

    noun = "star" if rating.value == 1 else "stars"
    message = f"Rated {rating.value} {noun}." if created else f"Rating updated to {rating.value} {noun}."
    flash(message, "success")
    return redirect(url_for("search.view_details", prompt_id=prompt_id) + "#rating-heading")


@feedback_bp.post(f"{PROMPT_URL}/reviews")
@AuthMiddleware.require_login
def create_review(prompt_id):
    raw_comment = request.form.get("comment", "")
    try:
        FeedbackService.create_review(g.user, prompt_id, raw_comment)
    except PromptNotAvailable:
        return _unavailable()
    except ForbiddenActionError:
        abort(403)
    except ValidationError as exc:
        return render_prompt_details(
            prompt_id,
            review_form_value=raw_comment,
            review_form_error=exc.errors.get("comment"),
            status=400,
        )

    flash("Review posted.", "success")
    return redirect(url_for("search.view_details", prompt_id=prompt_id) + "#reviews-heading")


@feedback_bp.route(f"{REVIEW_URL}/edit", methods=["GET", "POST"])
@AuthMiddleware.require_login
def edit_review(review_id):
    review = _owned_review(review_id)
    if request.method != "POST":
        return render_prompt_details(
            review.prompt_id,
            editing_review_id=review.id,
            edit_review_value=review.comment,
        )

    raw_comment = request.form.get("comment", "")
    try:
        FeedbackService.edit_review(review.id, g.user, raw_comment)
    except PromptNotAvailable:
        return _unavailable()
    except ForbiddenActionError:
        abort(403)
    except ValidationError as exc:
        return render_prompt_details(
            review.prompt_id,
            editing_review_id=review.id,
            edit_review_value=raw_comment,
            edit_review_error=exc.errors.get("comment"),
            status=400,
        )

    flash("Review updated.", "success")
    return redirect(url_for("search.view_details", prompt_id=review.prompt_id) + "#reviews-heading")


@feedback_bp.post(f"{REVIEW_URL}/delete")
@AuthMiddleware.require_login
def delete_review(review_id):
    review = _owned_review(review_id)
    try:
        prompt_id = FeedbackService.delete_review(review.id, g.user)
    except ForbiddenActionError:
        abort(403)
    if prompt_id is None:
        abort(404)

    flash("Review deleted.", "success")
    return redirect(url_for("search.view_details", prompt_id=prompt_id) + "#reviews-heading")
