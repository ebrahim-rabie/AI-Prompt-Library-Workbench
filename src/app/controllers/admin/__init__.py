"""Admin domain: report moderation and tag management, administrators only (FR-19, FR-20).

Views: templates/admin/.
"""
from .moderation_controller import moderation_bp
from .tag_controller import tag_bp

BLUEPRINTS = (tag_bp, moderation_bp)
