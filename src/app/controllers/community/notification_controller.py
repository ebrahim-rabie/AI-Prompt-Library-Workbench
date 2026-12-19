"""NotificationController - the signed-in user's in-app notifications (FR-25)."""

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from ...middleware.auth import AuthMiddleware
from ...repositories.transaction import PersistenceError
from ...services.errors import ForbiddenActionError, NotificationNotFound
from ...services.notification_service import NotificationService
from ...utils import safe_next_url

notification_bp = Blueprint("notifications", __name__)


@notification_bp.app_context_processor
def inject_unread_notifications():
    """Unread count for the nav badge on every page; None for visitors."""
    user = g.get("user")
    if user is None:
        return {"unread_notifications": None}
    try:
        return {"unread_notifications": NotificationService.unread_count(user)}
    except PersistenceError:
        # Error pages are rendered after a failed query too: the badge must not break them.
        return {"unread_notifications": None}


@notification_bp.get("/notifications")
@AuthMiddleware.require_login
def list_notifications():
    notifications_page = NotificationService.list_for(g.user, page=request.args.get("page", 1))
    return render_template("community/notifications.html", notifications_page=notifications_page)


@notification_bp.post("/notifications/<int(min=1, max=2147483647):notification_id>/read")
@AuthMiddleware.require_login
def mark_read(notification_id):
    """Mark one notification read, then go to what it is about (or back to the list)."""
    try:
        NotificationService.mark_read(g.user, notification_id)
    except NotificationNotFound:
        abort(404)
    except ForbiddenActionError:
        abort(403)
    return redirect(safe_next_url(request.form.get("next", "")) or url_for("notifications.list_notifications"))


@notification_bp.post("/notifications/read-all")
@AuthMiddleware.require_login
def mark_all_read():
    changed = NotificationService.mark_all_read(g.user)
    flash("All notifications marked as read." if changed else "You have no unread notifications.", "info")
    return redirect(url_for("notifications.list_notifications"))
