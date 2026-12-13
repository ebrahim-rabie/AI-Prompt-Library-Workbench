"""SearchController (Design Figure 3) - search and prompt details (FR-09, FR-11; Design Figure 7)."""
from flask import Blueprint, g, render_template, request

from ..models.enums import PromptStatus
from ..services.collection_service import CollectionService
from ..services.errors import PromptNotAvailable
from ..services.search_service import SearchService
from ..services.workbench_service import WorkbenchService
from . import PROMPT_URL

search_bp = Blueprint("search", __name__)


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
