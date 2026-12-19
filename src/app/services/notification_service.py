"""NotificationService - in-app notifications (FR-25).

The ``on_*`` methods are called by other services inside their own transaction, so a
notification is saved only if the action that caused it is saved too. They never commit.
"""
from ..models import Notification
from ..models.enums import ActionType, NotificationKind
from ..repositories.notification_repository import NotificationRepository
from ..repositories.transaction import transaction
from .errors import ForbiddenActionError, NotificationNotFound

PER_PAGE = 20


def _add(recipient_id, actor_id, kind, message, prompt_id=None):
    if recipient_id is None or recipient_id == actor_id:
        return None  # nobody is told about their own action
    # Unfollow + follow or delete + review again must not fill someone's list with copies.
    if actor_id is not None and NotificationRepository.has_unread(recipient_id, actor_id, kind, prompt_id):
        return None
    notification = Notification(
        recipient_id=recipient_id, actor_id=actor_id, prompt_id=prompt_id, kind=kind, message=message
    )
    NotificationRepository.add(notification)
    return notification


class NotificationService:
    # ---- events, joined to the caller's transaction ----
    @staticmethod
    def on_fork(source, actor):
        return _add(source.owner_id, actor.id, NotificationKind.FORK,
                    f"{actor.display_name} forked your prompt “{source.title}”.", source.id)

    @staticmethod
    def on_rating(prompt, actor, value):
        return _add(prompt.owner_id, actor.id, NotificationKind.RATING,
                    f"{actor.display_name} rated your prompt “{prompt.title}” {value}/5.", prompt.id)

    @staticmethod
    def on_review(prompt, actor):
        return _add(prompt.owner_id, actor.id, NotificationKind.REVIEW,
                    f"{actor.display_name} reviewed your prompt “{prompt.title}”.", prompt.id)

    @staticmethod
    def on_follow(author, follower):
        return _add(author.id, follower.id, NotificationKind.FOLLOW,
                    f"{follower.display_name} started following you.")

    @staticmethod
    def on_reports_resolved(reports, action_type):
        """Tell each reporter once that their report was handled (FR-19).

        The outcome is worded generally: a reporter is not told that someone was suspended.
        """
        outcome = ("no rule was broken, so the content stays"
                   if action_type == ActionType.DISMISS else "action was taken")
        told = set()
        created = []
        for report in reports:
            if report.reporter_id in told:
                continue
            told.add(report.reporter_id)
            if report.target_prompt is not None:
                prompt = report.target_prompt
                subject = f"the prompt “{prompt.title}”"
            else:
                prompt = report.target_review.prompt
                subject = f"a review on “{prompt.title}”"
            # actor_id is left empty: the administrator who decided is not shown to the reporter.
            created.append(_add(report.reporter_id, None, NotificationKind.REPORT_RESOLVED,
                                f"Your report about {subject} was reviewed: {outcome}.", prompt.id))
        return created

    # ---- the signed-in user's notifications ----
    @staticmethod
    def list_for(user, page=1):
        return NotificationRepository.page_for(user.id, page, PER_PAGE)

    @staticmethod
    def unread_count(user):
        return NotificationRepository.unread_count(user.id)

    @staticmethod
    def mark_read(user, notification_id):
        """Mark one notification read and return it. Raises NotificationNotFound or ForbiddenActionError."""
        notification = NotificationRepository.get(notification_id)
        if notification is None:
            raise NotificationNotFound()
        if notification.recipient_id != user.id:
            raise ForbiddenActionError("This notification belongs to another user.")
        if not notification.is_read:
            with transaction():
                notification.is_read = True
        return notification

    @staticmethod
    def mark_all_read(user):
        with transaction():
            return NotificationRepository.mark_all_read(user.id)
