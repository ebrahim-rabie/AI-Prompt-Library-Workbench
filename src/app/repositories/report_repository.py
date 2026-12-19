"""Reports on prompts and reviews."""

from ..extensions import db
from ..models import Report
from .base_repository import BaseRepository


class ReportRepository(BaseRepository):
    model = Report

    @staticmethod
    def delete_for_review(review_id):
        db.session.execute(db.delete(Report).where(Report.target_review_id == review_id))
