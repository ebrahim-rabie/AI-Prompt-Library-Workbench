"""SearchController (Design Figure 3) - search and prompt details (FR-09, FR-11; Design Figure 7)."""
from flask import Blueprint, g, render_template, request

from ..models.enums import PromptStatus, ReportReason
from ..services.errors import PromptNotAvailable
from ..services.feedback_service import FeedbackService
from ..services.report_service import ReportService
from ..services.search_service import SearchService
from ..services.workbench_service import WorkbenchService
from . import PROMPT_URL

search_bp = Blueprint("search", __name__)


def render_prompt_details(
    prompt_id,
    *,
    rating_error=None,
    review_form_value="",
    review_form_error=None,
    editing_review_id=None,
    edit_review_value=None,
    edit_review_error=None,
    report_prompt_open=False,
    report_prompt_values=None,
    report_prompt_errors=None,
    report_review_id=None,
    report_review_values=None,
    report_review_errors=None,
    status=200,
):
    viewer = g.get("user")
    try:
        details = SearchService.get_prompt_details(prompt_id, viewer=viewer)
    except PromptNotAvailable:
        details = None
    if details is None:
        return render_template("prompt_detail.html", unavailable=True), 404

    prompt = details["prompt"]
    version = details["version"]
    workbench_inputs = None
    user_feedback = {"rating": None, "review": None}
    reported_targets = {"prompt": False, "reviews": set()}
    if prompt.status == PromptStatus.PUBLISHED:
        if version is not None:
            workbench_inputs = WorkbenchService.build_inputs(version)
        user_feedback = FeedbackService.get_user_feedback(prompt.id, viewer)
        review_ids = [review.id for review in details["reviews"]]
        reported_targets = ReportService.get_user_reported_targets(viewer, prompt.id, review_ids)

    return render_template(
        "prompt_detail.html",
        unavailable=False,
        workbench_inputs=workbench_inputs,
        user_rating=user_feedback["rating"],
        user_review=user_feedback["review"],
        rating_error=rating_error,
        review_form_value=review_form_value,
        review_form_error=review_form_error,
        editing_review_id=editing_review_id,
        edit_review_value=edit_review_value,
        edit_review_error=edit_review_error,
        report_reasons=ReportReason.ALL,
        report_prompt_open=report_prompt_open,
        report_prompt_values=report_prompt_values or {},
        report_prompt_errors=report_prompt_errors or {},
        report_review_id=report_review_id,
        report_review_values=report_review_values or {},
        report_review_errors=report_review_errors or {},
        reported_prompt=reported_targets["prompt"],
        reported_review_ids=reported_targets["reviews"],
        **details,
    ), status


@search_bp.route("/search")
@search_bp.route("/")  # registered first, so url_for() builds "/"
def search():
    """Home and search page: published prompts matching the keyword, 12 per page."""
    keyword = request.args.get("q", "")
    search_results = SearchService.search_published(keyword=keyword, page=request.args.get("page", 1))
    return render_template("search.html", query=keyword, search_results=search_results)


@search_bp.route(PROMPT_URL)
def view_details(prompt_id):
    """Prompt details with the Workbench, or "Prompt not available" (Design Figure 7).

    A missing prompt and one the viewer may not see get the same 404 page, so the
    response does not tell anyone which IDs hold drafts or hidden prompts.
    """
    return render_prompt_details(prompt_id)
