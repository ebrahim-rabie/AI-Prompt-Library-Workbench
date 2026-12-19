"""Reports on prompts and reviews."""

from ..extensions import db
from ..models import Report
from ..models.enums import ReportStatus
from .base_repository import BaseRepository


class ReportRepository(BaseRepository):
    model = Report

    @staticmethod
    def delete_for_review(review_id):
        db.session.execute(db.delete(Report).where(Report.target_review_id == review_id))

    @staticmethod
    def has_reported(reporter_id, *, target_prompt_id=None, target_review_id=None):
        return db.session.scalar(
            db.select(Report.id).filter_by(
                reporter_id=reporter_id, target_prompt_id=target_prompt_id, target_review_id=target_review_id
            )
        ) is not None

    @staticmethod
    def reported_review_ids(reporter_id, review_ids):
        if not review_ids:
            return set()
        return set(db.session.scalars(
            db.select(Report.target_review_id).where(
                Report.reporter_id == reporter_id, Report.target_review_id.in_(review_ids)
            )
        ))

    @staticmethod
    def pending():
        return db.session.scalars(
            db.select(Report)
            .where(Report.status == ReportStatus.PENDING)
            .order_by(Report.created_at, Report.id)
        ).all()

    @staticmethod
    def pending_for_target(report):
        if report.target_prompt_id is not None:
            same_item = Report.target_prompt_id == report.target_prompt_id
        else:
            same_item = Report.target_review_id == report.target_review_id
        return db.session.scalars(
            db.select(Report).where(same_item, Report.status == ReportStatus.PENDING)
        ).all()
