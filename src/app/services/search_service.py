"""Public, published-only prompt search (FR-09)."""

from sqlalchemy.orm import joinedload, selectinload

from ..models import Prompt, Tag
from ..models.enums import PromptStatus


class SearchService:
    """Build paginated search results for the public prompt library."""

    DEFAULT_PER_PAGE = 12

    @staticmethod
    def search(query="", page=1, per_page=DEFAULT_PER_PAGE):
        """Return a Flask-SQLAlchemy pagination of published prompts.

        A non-empty query is matched literally, without interpreting ``%`` or
        ``_`` as SQL wildcards, against title, description, and tag names.
        Results are newest first with the prompt ID as a stable tie-breaker.
        """
        try:
            page = max(1, int(page))
        except (TypeError, ValueError):
            page = 1

        try:
            per_page = int(per_page)
        except (TypeError, ValueError):
            per_page = SearchService.DEFAULT_PER_PAGE
        if per_page < 1:
            per_page = SearchService.DEFAULT_PER_PAGE

        term = (query or "").strip()
        prompts = (
            Prompt.query
            .filter(Prompt.status == PromptStatus.PUBLISHED)
            .options(joinedload(Prompt.owner), selectinload(Prompt.tags))
        )

        if term:
            escaped_term = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{escaped_term}%"
            prompts = prompts.filter(
                Prompt.title.ilike(pattern, escape="\\")
                | Prompt.description.ilike(pattern, escape="\\")
                | Prompt.tags.any(Tag.name.ilike(pattern, escape="\\"))
            )

        prompts = prompts.order_by(Prompt.created_at.desc(), Prompt.id.desc())
        results = prompts.paginate(page=page, per_page=per_page, error_out=False)

        # Out-of-range page numbers resolve to the last available page, while
        # an empty result set consistently uses page 1.
        if page > results.pages and results.pages:
            results = prompts.paginate(page=results.pages, per_page=per_page, error_out=False)

        return results
