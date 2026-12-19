"""ModerationService (Design Figure 3) - the administrator's report queue (FR-19; UC-17; Figure 10).

listPending(), resolve(), hideTarget() and suspendUser() of Figure 3.
createReport() (FR-18, Figure 9) belongs to this service too and is added with FR-18.
"""
from ..models import ModerationAction
from ..models.enums import AccountStatus, ActionType, PromptStatus, ReportStatus, ReviewStatus
from ..repositories.moderation_action_repository import ModerationActionRepository
from ..repositories.prompt_repository import PromptRepository
from ..repositories.report_repository import ReportRepository
from ..repositories.transaction import transaction
from .errors import ValidationError
from .notification_service import NotificationService

NOTE_MAX = 500
ACTION_ERROR = "Choose Dismiss, Hide content or Suspend user."
NOTE_REQUIRED_ERROR = "Add a note to suspend a user."
NOTE_TOO_LONG_ERROR = f"Keep the note to {NOTE_MAX} characters or fewer."
ALREADY_RESOLVED_ERROR = "This report was already resolved."
# Not in the SRS: no FR restores a suspended account or manages administrators, so an
# administrator account is never suspended here; its content can still be hidden.
ADMIN_SUSPEND_ERROR = "Administrators cannot be suspended."


class ModerationService:
    @staticmethod
    def list_pending():
        """Pending reports, oldest first (UC-17 step 1)."""
        return ReportRepository.pending()

    @staticmethod
    def resolve(report_id, admin, action_type, note=None):
        """Apply an administrator decision in one transaction (Design Figure 10).

        Records a ModerationAction and marks this report and every other pending report
        about the same prompt or review as Resolved. Returns the action, or None when no
        report has this id. Raises ValidationError and changes nothing when the input is invalid.
        """
        report = ReportRepository.get(report_id)
        if report is None:
            return None
        if report.status != ReportStatus.PENDING:
            raise ValidationError({"report": ALREADY_RESOLVED_ERROR})

        note = (note or "").strip() or None
        errors = {}
        if action_type not in ActionType.ALL:
            errors["action"] = ACTION_ERROR
        elif action_type == ActionType.SUSPEND:
            if ModerationService._target_user(report).is_admin:
                errors["action"] = ADMIN_SUSPEND_ERROR
            elif note is None:
                errors["note"] = NOTE_REQUIRED_ERROR
        if note is not None and len(note) > NOTE_MAX:
            errors["note"] = NOTE_TOO_LONG_ERROR
        if errors:
            raise ValidationError(errors)

        with transaction():
            action = ModerationAction(admin_id=admin.id, action_type=action_type, note=note)
            ModerationActionRepository.add(action)
            if action_type == ActionType.HIDE:
                ModerationService.hide_target(report)
            elif action_type == ActionType.SUSPEND:
                ModerationService.suspend_user(ModerationService._target_user(report))
            resolved = ReportRepository.pending_for_target(report)
            for pending in resolved:
                pending.status = ReportStatus.RESOLVED
                pending.moderation_action = action
            NotificationService.on_reports_resolved(resolved, action_type)
        return action

    @staticmethod
    def hide_target(report):
        """Hide the reported prompt or review so it leaves every public page (A1)."""
        if report.target_prompt is not None:
            report.target_prompt.status = PromptStatus.HIDDEN
        else:
            report.target_review.status = ReviewStatus.HIDDEN

    @staticmethod
    def suspend_user(user):
        """Suspend the account and hide all of its published prompts (A2).

        The user cannot sign in any more; AuthMiddleware ends a session that is still open.
        """
        user.status = AccountStatus.SUSPENDED
        for prompt in PromptRepository.for_owner(user.id, PromptStatus.PUBLISHED):
            prompt.status = PromptStatus.HIDDEN

    @staticmethod
    def _target_user(report):
        """Owner of the reported prompt, or author of the reported review."""
        if report.target_prompt is not None:
            return report.target_prompt.owner
        return report.target_review.user
