"""Discovery domain: search, filters, prompt details, Discover feeds and the FAQ (FR-09 to FR-11, FR-23).

Views: templates/discovery/.
"""
from .discovery_controller import discovery_bp
from .page_controller import page_bp
from .search_controller import search_bp

BLUEPRINTS = (search_bp, discovery_bp, page_bp)
