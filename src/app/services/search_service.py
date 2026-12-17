"""SearchService (Design Figure 3) - search and prompt details (FR-09, FR-11; UC-04, UC-06).

Implemented now: search_published() by keyword and get_prompt_details() (Design Figure 7).
Still to add for FR-10: the filters and sort order of search_published().
"""

from sqlalchemy.orm import joinedload, selectinload

from ..extensions import db
from ..models import Prompt, Review, Tag
from ..models.enums import PromptStatus, ReviewStatus
from .errors import PromptNotAvailable


class SearchService:
    """Build paginated search results for the public prompt library."""

    DEFAULT_PER_PAGE = 12

    @staticmethod
    def search_published(keyword="", page=1, per_page=DEFAULT_PER_PAGE):
        """Return a Flask-SQLAlchemy pagination of published prompts.

        A non-empty keyword is matched literally, without interpreting ``%`` or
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

        term = (keyword or "").strip()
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

    @staticmethod
    def get_prompt_details(prompt_id, viewer=None):
        """Return the data of the details page, or None when no prompt has this ID.

        Raises PromptNotAvailable when the prompt is not published and the viewer is
        not its owner (Design Figure 7, alternative flow A3).
        """
        prompt = db.session.get(Prompt, prompt_id)
        if prompt is None:
            return None
        if prompt.owner is not None and prompt.owner.is_suspended:
            raise PromptNotAvailable()
        is_owner = viewer is not None and viewer.id == prompt.owner_id
        if prompt.status != PromptStatus.PUBLISHED and not is_owner:
            raise PromptNotAvailable()

        reviews = (
            Review.query.filter_by(prompt_id=prompt.id, status=ReviewStatus.VISIBLE)
            .order_by(Review.created_at.desc(), Review.id.desc())
            .all()
        )
        return {
            "prompt": prompt,
            "version": prompt.latest_version(),
            "reviews": reviews,
            "is_owner": is_owner,
        }
