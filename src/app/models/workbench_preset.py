"""WorkbenchPreset entity (table: workbench_presets) - saved Workbench variable sets (Bonus FR-22)."""

import json

from sqlalchemy import UniqueConstraint

from ..extensions import db
from ..utils import utcnow


class WorkbenchPreset(db.Model):
    __tablename__ = "workbench_presets"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    prompt_id = db.Column(db.Integer, db.ForeignKey("prompts.id"), nullable=False, index=True)
    name = db.Column(db.String(60), nullable=False)
    values_json = db.Column(db.Text, nullable=False, default="{}")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    __table_args__ = (
        UniqueConstraint("user_id", "prompt_id", "name", name="uq_workbench_presets_user_prompt_name"),
    )

    user = db.relationship("User", backref=db.backref("workbench_presets", lazy="dynamic", cascade="all, delete-orphan"))
    prompt = db.relationship("Prompt", backref=db.backref("workbench_presets", lazy="dynamic", cascade="all, delete-orphan"))

    @property
    def values(self):
        try:
            parsed = json.loads(self.values_json or "{}")
            return parsed if isinstance(parsed, dict) else {}
        except ValueError:
            return {}

    @values.setter
    def values(self, data):
        self.values_json = json.dumps(data or {}, ensure_ascii=False)

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "values": self.values,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }

    def __repr__(self):
        return f"<WorkbenchPreset {self.id} user={self.user_id} prompt={self.prompt_id} {self.name!r}>"
