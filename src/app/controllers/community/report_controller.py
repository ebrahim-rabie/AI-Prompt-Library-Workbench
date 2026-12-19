"""Routes for reporting prompts and reviews."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from ...middleware.auth import AuthMiddleware
from ...services.errors import ForbiddenActionError, PromptNotAvailable, ValidationError
from ...services.feedback_service import FeedbackService
from ...services.report_service import ReportService
from .. import PROMPT_URL, REVIEW_URL
from ..discovery.search_controller import render_prompt_details

report_bp = Blueprint("reports", __name__)


def _unavailable():
    return render_template("discovery/prompt_detail.html", unavailable=True), 404


@report_bp.post(f"{PROMPT_URL}/report")
@AuthMiddleware.require_login
def report_prompt(prompt_id):
    reason = request.form.get("reason", "")
    details = request.form.get("details", "")
    try:
        ReportService.report_prompt(g.user, prompt_id, reason, details)
    except PromptNotAvailable:
        return _unavailable()
    except ForbiddenActionError:
        abort(403)
    except ValidationError as exc:
        return render_prompt_details(
            prompt_id,
            report_prompt_open=True,
            report_prompt_values={"reason": reason, "details": details},
            report_prompt_errors=exc.errors,
            status=400,
        )

    flash("Report submitted. Thank you for helping keep the library safe.", "success")
    return redirect(url_for("search.view_details", prompt_id=prompt_id))


@report_bp.post(f"{REVIEW_URL}/report")
@AuthMiddleware.require_login
def report_review(review_id):
    reason = request.form.get("reason", "")
    details = request.form.get("details", "")
    review = FeedbackService.get_review(review_id)
    try:
        ReportService.report_review(g.user, review_id, reason, details)
    except PromptNotAvailable:
        return _unavailable()
    except ForbiddenActionError:
        abort(403)
    except ValidationError as exc:
        return render_prompt_details(
            review.prompt_id,
            report_review_id=review.id,
            report_review_values={"reason": reason, "details": details},
            report_review_errors=exc.errors,
            status=400,
        )

    flash("Report submitted. Thank you for helping keep the library safe.", "success")
    return redirect(url_for("search.view_details", prompt_id=review.prompt_id) + f"#review-{review.id}")
