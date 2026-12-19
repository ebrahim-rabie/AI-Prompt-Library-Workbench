"""SearchController (Design Figure 3) - search, filter, sort and prompt details.

Covers FR-09, FR-10, FR-11 (Design Figure 7).
"""
from flask import Blueprint, g, render_template, request

from ...models.enums import PromptStatus, ReportReason, TargetModel
from ...services.collection_service import CollectionService
from ...services.errors import PromptNotAvailable
from ...services.feedback_service import FeedbackService
from ...services.follow_service import FollowService
from ...services.report_service import ReportService
from ...services.search_service import (
    MIN_RATING_OPTIONS,
    SORT_NEWEST,
    SORT_OPTIONS,
    SearchService,
    normalize_min_rating,
    normalize_sort,
    normalize_tag_ids,
    normalize_target_model,
)
from ...services.tag_service import TagService
from ...services.workbench_service import WorkbenchService
from .. import PROMPT_URL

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
        return render_template("discovery/prompt_detail.html", unavailable=True), 404

    prompt = details["prompt"]
    version = details["version"]
    workbench_inputs = None
    collections = []
    user_feedback = {"rating": None, "review": None}
    reported_targets = {"prompt": False, "reviews": set()}
    author_follower_count = 0
    is_following_author = False
    if prompt.status == PromptStatus.PUBLISHED:
        if version is not None:
            workbench_inputs = WorkbenchService.build_inputs(version)
        if viewer is not None:
            collections = CollectionService.list_collections(viewer)
        user_feedback = FeedbackService.get_user_feedback(prompt.id, viewer)
        review_ids = [review.id for review in details["reviews"]]
        reported_targets = ReportService.get_user_reported_targets(viewer, prompt.id, review_ids)
        author_follower_count = FollowService.follower_count(prompt.owner_id)
        is_following_author = FollowService.is_following(viewer, prompt.owner_id)

    return render_template(
        "discovery/prompt_detail.html",
        unavailable=False,
        workbench_inputs=workbench_inputs,
        collections=collections,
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
        author_follower_count=author_follower_count,
        is_following_author=is_following_author,
        **details,
    ), status


def _pagination_params(keyword, tag_ids, target_model, min_rating, sort):
    """Build clean query arguments for pagination links, omitting default/empty values."""
    params = {}
    if keyword:
        params["q"] = keyword
    if tag_ids:
        params["tag"] = tag_ids
    if target_model:
        params["model"] = target_model
    if min_rating is not None:
        params["min_rating"] = min_rating
    if sort != SORT_NEWEST:
        params["sort"] = sort
    return params


@search_bp.route("/search")
@search_bp.route("/")  # registered first, so url_for() builds "/"
def search():
    """Home and search page: published prompts matching keyword, filters and sort, 12 per page."""
    keyword = request.args.get("q", "")
    selected_tag_ids = normalize_tag_ids(request.args.getlist("tag"))
    selected_model = normalize_target_model(request.args.get("model", ""))
    selected_min_rating = normalize_min_rating(request.args.get("min_rating", ""))
    selected_sort = normalize_sort(request.args.get("sort", SORT_NEWEST))

    search_results = SearchService.search_published(
        keyword=keyword,
        page=request.args.get("page", 1),
        tag_ids=selected_tag_ids,
        target_model=selected_model,
        min_rating=selected_min_rating,
        sort=selected_sort,
    )
    rating_counts = SearchService.rating_counts_for(search_results.items)
    all_tags = TagService.list_all()
    has_active_filters = bool(
        selected_tag_ids or selected_model or selected_min_rating is not None or selected_sort != SORT_NEWEST
    )
    page_params = _pagination_params(
        keyword, selected_tag_ids, selected_model, selected_min_rating, selected_sort
    )

    return render_template(
        "discovery/search.html",
        query=keyword,
        search_results=search_results,
        rating_counts=rating_counts,
        all_tags=all_tags,
        selected_tag_ids=set(selected_tag_ids),
        target_models=TargetModel.ALL,
        selected_model=selected_model,
        min_rating_options=MIN_RATING_OPTIONS,
        selected_min_rating=selected_min_rating,
        sort_options=SORT_OPTIONS,
        selected_sort=selected_sort,
        has_active_filters=has_active_filters,
        page_params=page_params,
    )


@search_bp.route(PROMPT_URL)
def view_details(prompt_id):
    """Prompt details with the Workbench, or "Prompt not available" (Design Figure 7).

    A missing prompt and one the viewer may not see get the same 404 page, so the
    response does not tell anyone which IDs hold drafts or hidden prompts.
    """
    return render_prompt_details(prompt_id)