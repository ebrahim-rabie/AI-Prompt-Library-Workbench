"""Home search and FAQ pages (FR-09; SRS 2.7 User Documentation)."""
from flask import Blueprint, render_template, request

from ..services.search_service import SearchService

page_bp = Blueprint("pages", __name__)


@page_bp.route("/")
def home():
    query = request.args.get("q", "")
    search_results = SearchService.search(query=query, page=request.args.get("page", 1))
    return render_template("home.html", query=query, search_results=search_results)


@page_bp.route("/faq")
def faq():
    return render_template("faq.html")
