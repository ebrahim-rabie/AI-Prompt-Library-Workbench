"""Community domain: collections, ratings, reviews, reports, follows and notifications (FR-15 to FR-18, FR-24, FR-25).

Views: templates/community/.
"""
from .collection_controller import collection_bp
from .feedback_controller import feedback_bp
from .follow_controller import follow_bp
from .notification_controller import notification_bp
from .report_controller import report_bp

BLUEPRINTS = (feedback_bp, report_bp, collection_bp, follow_bp, notification_bp)
