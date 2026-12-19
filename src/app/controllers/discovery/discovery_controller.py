"""DiscoveryController - Trending & Recommended prompts page (Bonus FR-23)."""

from flask import Blueprint, g, render_template, request

from ...services.discovery_service import DiscoveryService

discovery_bp = Blueprint("discovery", __name__)


@discovery_bp.get("/discover")
def discover():
    """Render Trending or Recommended published prompts."""
    result = DiscoveryService.discover(
        mode=request.args.get("tab", "trending"),
        user=g.get("user"),
    )
    return render_template("discovery/discover.html", **result)
