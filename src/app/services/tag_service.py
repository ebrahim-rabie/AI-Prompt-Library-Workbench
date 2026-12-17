"""TagService (Design Figure 3) - the tag list (FR-05, FR-20; UC-11).

listAll(), add(), rename() and deleteIfUnused() of Figure 3, plus usage_counts()
for the usage column of the tag table (Design Figure 15).
"""
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import Tag, prompt_tags
from ..models.enums import TagCategory
from ..models.validators import validate_tag_name
from .errors import ValidationError

DUPLICATE_NAME_ERROR = "A tag with this name already exists."
CATEGORY_ERROR = "Choose Domain or Task."
TAG_IN_USE_ERROR = "Tag in use, rename it instead."


class TagService:
    @staticmethod
    def list_all():
        """Every tag, sorted by name."""
        return db.session.scalars(db.select(Tag).order_by(Tag.name)).all()

    @staticmethod
    def usage_counts():
        """Number of prompts (any status) per tag id; unused tags are left out."""
        rows = db.session.execute(
            db.select(prompt_tags.c.tag_id, func.count()).group_by(prompt_tags.c.tag_id)
        ).all()
        return {tag_id: count for tag_id, count in rows}

    @staticmethod
    def add(name, category):
        """Create a tag after the FR-20 checks. Raises ValidationError."""
        name = (name or "").strip()
        errors = {}
        name_error = TagService._name_error(name)
        if name_error:
            errors["name"] = name_error
        if category not in TagCategory.ALL:
            errors["category"] = CATEGORY_ERROR
        if errors:
            raise ValidationError(errors)

        tag = Tag(name=name, category=category)
        db.session.add(tag)
        TagService._commit_name()
        return tag

    @staticmethod
    def rename(tag_id, new_name):
        """Rename a tag with the same checks as add(). Returns None for an unknown tag."""
        tag = db.session.get(Tag, tag_id)
        if tag is None:
            return None
        new_name = (new_name or "").strip()
        name_error = TagService._name_error(new_name, ignore_id=tag.id)
        if name_error:
            raise ValidationError({"name": name_error})

        tag.name = new_name
        TagService._commit_name()
        return tag

    @staticmethod
    def delete_if_unused(tag_id):
        """Delete a tag that no prompt uses. Returns None for an unknown tag, True when deleted."""
        tag = db.session.get(Tag, tag_id)
        if tag is None:
            return None
        in_use = db.session.scalar(
            db.select(func.count()).select_from(prompt_tags).where(prompt_tags.c.tag_id == tag.id)
        )
        if in_use:
            raise ValidationError({"tag": TAG_IN_USE_ERROR})

        db.session.delete(tag)
        db.session.commit()
        return True

    @staticmethod
    def _commit_name():
        """Commit a new or changed name; another admin may have saved the same name since the check."""
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            raise ValidationError({"name": DUPLICATE_NAME_ERROR}) from None

    @staticmethod
    def _name_error(name, ignore_id=None):
        """Length check, then uniqueness without regard to letter case (FR-20)."""
        error = validate_tag_name(name)
        if error:
            return error
        query = db.select(Tag.id).where(func.lower(Tag.name) == name.lower())
        if ignore_id is not None:
            query = query.where(Tag.id != ignore_id)
        if db.session.scalar(query) is not None:
            return DUPLICATE_NAME_ERROR
        return None
