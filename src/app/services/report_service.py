"""Prompt and review reporting."""
from ..models import Report
from ..models.enums import PromptStatus, ReportReason, ReportStatus, ReviewStatus
from ..repositories.prompt_repository import PromptRepository
from ..repositories.report_repository import ReportRepository
from ..repositories.review_repository import ReviewRepository
from ..repositories.transaction import ConstraintViolation, transaction
from .errors import AlreadyReportedError, ForbiddenActionError, PromptNotAvailable, ValidationError

DETAILS_MAX = 300
REASON_ERROR = "Choose a report reason."
DETAILS_TOO_LONG_ERROR = f"Keep details to {DETAILS_MAX} characters or fewer."
ALREADY_REPORTED_PROMPT_ERROR = "You have already reported this prompt."
ALREADY_REPORTED_REVIEW_ERROR = "You have already reported this review."
OWN_PROMPT_REPORT_ERROR = "You cannot report your own prompt."
OWN_REVIEW_REPORT_ERROR = "You cannot report your own review."


def _validate_report_input(reason, details):
    errors = {}
    if reason not in ReportReason.ALL:
        errors["reason"] = REASON_ERROR
    cleaned_details = (details or "").strip() or None
    if cleaned_details is not None and len(cleaned_details) > DETAILS_MAX:
        errors["details"] = DETAILS_TOO_LONG_ERROR
    if errors:
        raise ValidationError(errors)
    return reason, cleaned_details


class ReportService:
    @staticmethod
    def create_report(reporter, *, prompt_id=None, review_id=None, reason, details=None):
        if (prompt_id is None) == (review_id is None):
            raise ValueError("Specify exactly one of prompt_id or review_id.")

        if prompt_id is not None:
            prompt = PromptRepository.get(prompt_id)
            if prompt is None or prompt.status != PromptStatus.PUBLISHED:
                raise PromptNotAvailable()
            if prompt.owner is not None and prompt.owner.is_suspended:
                raise PromptNotAvailable()
            if prompt.owner_id == reporter.id:
                raise ForbiddenActionError(OWN_PROMPT_REPORT_ERROR)

            already_error = ALREADY_REPORTED_PROMPT_ERROR
            target_kwargs = {"target_prompt_id": prompt.id, "target_review_id": None}
        else:
            review = ReviewRepository.get(review_id)
            if review is None or review.status != ReviewStatus.VISIBLE:
                raise PromptNotAvailable()
            if review.prompt is None or review.prompt.status != PromptStatus.PUBLISHED:
                raise PromptNotAvailable()
            if review.prompt.owner is not None and review.prompt.owner.is_suspended:
                raise PromptNotAvailable()
            if review.user_id == reporter.id:
                raise ForbiddenActionError(OWN_REVIEW_REPORT_ERROR)

            already_error = ALREADY_REPORTED_REVIEW_ERROR
            target_kwargs = {"target_prompt_id": None, "target_review_id": review.id}

        if ReportRepository.has_reported(reporter.id, **target_kwargs):
            raise AlreadyReportedError(already_error)

        valid_reason, cleaned_details = _validate_report_input(reason, details)
        report = Report(
            reporter_id=reporter.id,
            reason=valid_reason,
            details=cleaned_details,
            status=ReportStatus.PENDING,
            **target_kwargs,
        )
        try:
            with transaction():
                ReportRepository.add(report)
        except ConstraintViolation as exc:
            raise AlreadyReportedError(already_error) from exc
        return report

    @staticmethod
    def report_prompt(reporter, prompt_id, reason, details=None):
        return ReportService.create_report(
            reporter, prompt_id=prompt_id, reason=reason, details=details
        )

    @staticmethod
    def report_review(reporter, review_id, reason, details=None):
        return ReportService.create_report(
            reporter, review_id=review_id, reason=reason, details=details
        )

    @staticmethod
    def get_user_reported_targets(user, prompt_id, review_ids):
        if user is None:
            return {"prompt": False, "reviews": set()}

        prompt_reported = ReportRepository.has_reported(user.id, target_prompt_id=prompt_id)
        reported_reviews = ReportRepository.reported_review_ids(user.id, review_ids)
        return {"prompt": prompt_reported, "reviews": reported_reviews}
