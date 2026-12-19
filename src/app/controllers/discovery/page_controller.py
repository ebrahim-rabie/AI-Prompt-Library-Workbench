"""PageController (Design Figure 3) - the FAQ page (SRS 2.7 User Documentation).

The home page is the search page of SearchController (Design Figure 11).
"""
from flask import Blueprint, render_template

page_bp = Blueprint("pages", __name__)


@page_bp.route("/faq")
def faq():
    return render_template("discovery/faq.html")
