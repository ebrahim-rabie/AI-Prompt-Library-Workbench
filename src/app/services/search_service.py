"""SearchService (Design Figure 3) - search, filter, sort and prompt details.

Covers FR-09, FR-10, FR-11 (UC-04, UC-05, UC-06; Design Figure 7) and hides prompts
whose owners are suspended (FR-19).
"""

from ..models.enums import AccountStatus, PromptStatus, TargetModel
from ..patterns.strategies import DEFAULT_SORT_REGISTRY
from ..repositories.prompt_repository import PromptRepository
from ..repositories.rating_repository import RatingRepository
from ..repositories.review_repository import ReviewRepository
from .errors import PromptNotAvailable

MAX_ID = 2_147_483_647  # PostgreSQL INTEGER maximum

SORT_NEWEST = "newest"
SORT_HIGHEST_RATED = "highest_rated"
SORT_MOST_FORKED = "most_forked"
SORT_OPTIONS = DEFAULT_SORT_REGISTRY.options()
VALID_SORTS = DEFAULT_SORT_REGISTRY.keys()
MIN_RATING_OPTIONS = (3, 4)


def normalize_tag_ids(raw_tag_ids):
    """Return sorted unique positive tag IDs, ignoring invalid values."""
    if raw_tag_ids is None:
        return []
    if isinstance(raw_tag_ids, (str, int)):
        raw_tag_ids = [raw_tag_ids]
    parsed = set()
    for raw in raw_tag_ids:
        try:
            tag_id = int(str(raw).strip())
        except (TypeError, ValueError):
            continue
        if 1 <= tag_id <= MAX_ID:
            parsed.add(tag_id)
    return sorted(parsed)


def normalize_target_model(target_model):
    """Return a valid TargetModel value or empty string."""
    value = (target_model or "").strip()
    return value if value in TargetModel.ALL else ""


def normalize_min_rating(min_rating):
    """Return an allowed minimum rating threshold (3 or 4) or None."""
    if min_rating is None or min_rating == "":
        return None
    try:
        numeric = int(str(min_rating).strip())
    except (TypeError, ValueError):
        return None
    return numeric if numeric in MIN_RATING_OPTIONS else None


def normalize_sort(sort, sort_registry=DEFAULT_SORT_REGISTRY):
    """Return a supported sort key, defaulting to newest."""
    return sort_registry.normalize(sort)


class SearchService:
    """Build paginated, filtered and sorted search results for the public library."""

    DEFAULT_PER_PAGE = 12

    @staticmethod
    def search_published(
        keyword="",
        page=1,
        per_page=DEFAULT_PER_PAGE,
        *,
        tag_ids=None,
        target_model="",
        min_rating=None,
        sort=SORT_NEWEST,
        sort_registry=DEFAULT_SORT_REGISTRY,
    ):
        """Return a Flask-SQLAlchemy pagination of published prompts from active owners.

        A non-empty keyword is matched literally, without interpreting ``%`` or
        ``_`` as SQL wildcards, against title, description, and tag names.
        Multiple tag filters narrow results (AND semantics).
        """
        return PromptRepository.search(
            term=(keyword or "").strip(),
            tag_ids=normalize_tag_ids(tag_ids),
            target_model=normalize_target_model(target_model),
            min_rating=normalize_min_rating(min_rating),
            sort_strategy=sort_registry.get(sort),
            page=page, per_page=per_page, default_per_page=SearchService.DEFAULT_PER_PAGE,
        )

    @staticmethod
    def rating_counts_for(prompts):
        """Fetch rating counts for a page of prompts in one query (avoids N+1 for NFR-01)."""
        return RatingRepository.counts_for([prompt.id for prompt in prompts])

    @staticmethod
    def get_prompt_details(prompt_id, viewer=None):
        """Return the data of the details page, or None when no prompt has this ID.

        Raises PromptNotAvailable when the prompt is not published (or its owner is
        suspended) and the viewer is not its owner (Design Figure 7, alternative flow A3).
        """
        prompt = PromptRepository.get(prompt_id)
        if prompt is None:
            return None
        if prompt.owner is not None and prompt.owner.is_suspended:
            raise PromptNotAvailable()
        is_owner = viewer is not None and viewer.id == prompt.owner_id
        owner_suspended = prompt.owner is not None and prompt.owner.status != AccountStatus.ACTIVE
        if (prompt.status != PromptStatus.PUBLISHED or owner_suspended) and not is_owner:
            raise PromptNotAvailable()

        return {
            "prompt": prompt,
            "version": prompt.latest_version(),
            "reviews": ReviewRepository.visible_for(prompt.id),
            "rating_count": RatingRepository.count_for(prompt),
            "is_owner": is_owner,
        }
