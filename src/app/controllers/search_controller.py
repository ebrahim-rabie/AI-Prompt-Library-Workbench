"""SearchController (Design Figure 3) - search, filter, sort and prompt details.

Covers FR-09, FR-10, FR-11 (Design Figure 7).
"""
from flask import Blueprint, g, render_template, request

from ..models.enums import PromptStatus, TargetModel
from ..services.collection_service import CollectionService
from ..services.errors import PromptNotAvailable
from ..services.search_service import (
    MIN_RATING_OPTIONS,
    SORT_NEWEST,
    SORT_OPTIONS,
    SearchService,
    normalize_min_rating,
    normalize_sort,
    normalize_tag_ids,
    normalize_target_model,
)
from ..services.tag_service import TagService
from ..services.workbench_service import WorkbenchService
from . import PROMPT_URL

search_bp = Blueprint("search", __name__)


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
        "search.html",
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
    viewer = g.get("user")
    try:
        details = SearchService.get_prompt_details(prompt_id, viewer=viewer)
    except PromptNotAvailable:
        details = None
    if details is None:
        return render_template("prompt_detail.html", unavailable=True), 404

    version = details["version"]
    workbench_inputs = None
    collections = []
    if details["prompt"].status == PromptStatus.PUBLISHED:
        if version is not None:
            workbench_inputs = WorkbenchService.build_inputs(version)
        if viewer is not None:
            collections = CollectionService.list_collections(viewer)
    return render_template("prompt_detail.html", unavailable=False,
                           workbench_inputs=workbench_inputs, collections=collections, **details)
