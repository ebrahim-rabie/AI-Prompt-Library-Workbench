"""TagService (Design Figure 3) - the tag list (FR-05, FR-20; UC-11).

listAll(), add(), rename() and deleteIfUnused() of Figure 3, plus usage_counts()
for the usage column of the tag table (Design Figure 15).
"""
from ..models import Tag
from ..models.enums import TagCategory
from ..models.validators import validate_tag_name
from ..repositories.tag_repository import TagRepository
from ..repositories.transaction import ConstraintViolation, transaction
from .errors import ValidationError

DUPLICATE_NAME_ERROR = "A tag with this name already exists."
CATEGORY_ERROR = "Choose Domain or Task."
TAG_IN_USE_ERROR = "Tag in use, rename it instead."


class TagService:
    @staticmethod
    def get(tag_id):
        return TagRepository.get(tag_id)

    @staticmethod
    def list_all():
        """Every tag, sorted by name."""
        return TagRepository.list_all()

    @staticmethod
    def usage_counts():
        """Number of prompts (any status) per tag id; unused tags are left out."""
        return TagRepository.usage_counts()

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
        TagService._save(tag)
        return tag

    @staticmethod
    def rename(tag_id, new_name):
        """Rename a tag with the same checks as add(). Returns None for an unknown tag."""
        tag = TagRepository.get(tag_id)
        if tag is None:
            return None
        new_name = (new_name or "").strip()
        name_error = TagService._name_error(new_name, ignore_id=tag.id)
        if name_error:
            raise ValidationError({"name": name_error})

        tag.name = new_name
        TagService._save(tag)
        return tag

    @staticmethod
    def delete_if_unused(tag_id):
        """Delete a tag that no prompt uses. Returns None for an unknown tag, True when deleted."""
        tag = TagRepository.get(tag_id)
        if tag is None:
            return None
        if TagRepository.in_use(tag.id):
            raise ValidationError({"tag": TAG_IN_USE_ERROR})

        with transaction():
            TagRepository.delete(tag)
        return True

    @staticmethod
    def _save(tag):
        """Commit a new or changed name; another admin may have saved the same name since the check."""
        try:
            with transaction():
                TagRepository.add(tag)
        except ConstraintViolation:
            raise ValidationError({"name": DUPLICATE_NAME_ERROR}) from None

    @staticmethod
    def _name_error(name, ignore_id=None):
        """Length check, then uniqueness without regard to letter case (FR-20)."""
        error = validate_tag_name(name)
        if error:
            return error
        if TagRepository.name_taken(name, ignore_id):
            return DUPLICATE_NAME_ERROR
        return None
