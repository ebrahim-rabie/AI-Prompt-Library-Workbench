"""ModerationController - listQueue(), resolve() (Design Figure 3; FR-19; UC-17; Figure 10).

Every route is for administrators only: 401 when signed out, 403 for other users (A3, NFR-02b).
"""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from ...middleware.auth import AuthMiddleware
from ...models.enums import ActionType
from ...services.errors import ValidationError
from ...services.moderation_service import NOTE_MAX, ModerationService
from .. import MAX_PROMPT_ID

moderation_bp = Blueprint("moderation", __name__, url_prefix="/admin/reports")

ACTION_LABELS = {
    ActionType.DISMISS: "Dismiss",
    ActionType.HIDE: "Hide content",
    ActionType.SUSPEND: "Suspend user",
}
DONE_MESSAGES = {
    ActionType.DISMISS: "Report dismissed.",
    ActionType.HIDE: "Content hidden.",
    ActionType.SUSPEND: "User suspended and their published prompts hidden.",
}


def _render(form_report_id=None, form_values=None, form_errors=None, status=200):
    return render_template(
        "admin/reports.html",
        reports=ModerationService.list_pending(),
        action_labels=ACTION_LABELS,
        note_max=NOTE_MAX,
        form_report_id=form_report_id,
        form_values=form_values or {},
        form_errors=form_errors or {},
    ), status


@moderation_bp.route("", methods=["GET"])
@AuthMiddleware.require_admin
def list_queue():
    return _render()


@moderation_bp.route(f"/<int(min=1, max={MAX_PROMPT_ID}):report_id>/resolve", methods=["POST"])
@AuthMiddleware.require_admin
def resolve(report_id):
    values = {"action": request.form.get("action", ""), "note": request.form.get("note", "")}
    try:
        action = ModerationService.resolve(report_id, g.user, values["action"], values["note"])
    except ValidationError as exc:
        if "report" in exc.errors:
            flash(exc.errors["report"], "error")
            return redirect(url_for("moderation.list_queue"))
        return _render(form_report_id=report_id, form_values=values, form_errors=exc.errors, status=400)
    if action is None:
        abort(404)

    flash(DONE_MESSAGES[action.action_type], "success")
    return redirect(url_for("moderation.list_queue"))
