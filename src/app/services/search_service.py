"""SearchService (Design Figure 3) - search, filter, sort and prompt details.

Covers FR-09, FR-10, FR-11 (UC-04, UC-05, UC-06; Design Figure 7) and hides prompts
whose owners are suspended (FR-19).
"""

from sqlalchemy import func
from sqlalchemy.orm import contains_eager, selectinload

from ..extensions import db
from ..models import Prompt, Rating, Review, Tag, User
from ..models.enums import AccountStatus, PromptStatus, ReviewStatus, TargetModel
from .errors import PromptNotAvailable

MAX_ID = 2_147_483_647  # PostgreSQL INTEGER maximum

SORT_NEWEST = "newest"
SORT_HIGHEST_RATED = "highest_rated"
SORT_MOST_FORKED = "most_forked"
SORT_OPTIONS = (
    (SORT_NEWEST, "Newest"),
    (SORT_HIGHEST_RATED, "Highest rated"),
    (SORT_MOST_FORKED, "Most forked"),
)
VALID_SORTS = {key for key, _ in SORT_OPTIONS}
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


def normalize_sort(sort):
    """Return a supported sort key, defaulting to newest."""
    value = (sort or "").strip()
    return value if value in VALID_SORTS else SORT_NEWEST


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
    ):
        """Return a Flask-SQLAlchemy pagination of published prompts from active owners.

        A non-empty keyword is matched literally, without interpreting ``%`` or
        ``_`` as SQL wildcards, against title, description, and tag names.
        Multiple tag filters narrow results (AND semantics).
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
        clean_tag_ids = normalize_tag_ids(tag_ids)
        clean_model = normalize_target_model(target_model)
        clean_min_rating = normalize_min_rating(min_rating)
        clean_sort = normalize_sort(sort)

        prompts = (
            Prompt.query
            .join(Prompt.owner)
            .filter(
                Prompt.status == PromptStatus.PUBLISHED,
                User.status == AccountStatus.ACTIVE,
            )
            .options(contains_eager(Prompt.owner), selectinload(Prompt.tags))
        )

        if term:
            escaped_term = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{escaped_term}%"
            prompts = prompts.filter(
                Prompt.title.ilike(pattern, escape="\\")
                | Prompt.description.ilike(pattern, escape="\\")
                | Prompt.tags.any(Tag.name.ilike(pattern, escape="\\"))
            )

        for tag_id in clean_tag_ids:
            prompts = prompts.filter(Prompt.tags.any(Tag.id == tag_id))

        if clean_model:
            prompts = prompts.filter(Prompt.target_model == clean_model)

        if clean_min_rating is not None:
            prompts = prompts.filter(Prompt.average_rating >= clean_min_rating)

        if clean_sort == SORT_HIGHEST_RATED:
            prompts = prompts.order_by(Prompt.average_rating.desc(), Prompt.created_at.desc(), Prompt.id.desc())
        elif clean_sort == SORT_MOST_FORKED:
            prompts = prompts.order_by(Prompt.fork_count.desc(), Prompt.created_at.desc(), Prompt.id.desc())
        else:
            prompts = prompts.order_by(Prompt.created_at.desc(), Prompt.id.desc())

        results = prompts.paginate(page=page, per_page=per_page, error_out=False)

        # Out-of-range page numbers resolve to the last available page, while
        # an empty result set consistently uses page 1.
        if page > results.pages and results.pages:
            results = prompts.paginate(page=results.pages, per_page=per_page, error_out=False)

        return results

    @staticmethod
    def rating_counts_for(prompts):
        """Fetch rating counts for a page of prompts in one query (avoids N+1 for NFR-01)."""
        prompt_ids = [prompt.id for prompt in prompts]
        if not prompt_ids:
            return {}
        rows = db.session.execute(
            db.select(Rating.prompt_id, func.count(Rating.id))
            .where(Rating.prompt_id.in_(prompt_ids))
            .group_by(Rating.prompt_id)
        ).all()
        return {prompt_id: count for prompt_id, count in rows}

    @staticmethod
    def get_prompt_details(prompt_id, viewer=None):
        """Return the data of the details page, or None when no prompt has this ID.

        Raises PromptNotAvailable when the prompt is not published (or its owner is
        suspended) and the viewer is not its owner (Design Figure 7, alternative flow A3).
        """
        prompt = db.session.get(Prompt, prompt_id)
        if prompt is None:
            return None
        if prompt.owner is not None and prompt.owner.is_suspended:
            raise PromptNotAvailable()
        is_owner = viewer is not None and viewer.id == prompt.owner_id
        owner_suspended = prompt.owner is not None and prompt.owner.status != AccountStatus.ACTIVE
        if (prompt.status != PromptStatus.PUBLISHED or owner_suspended) and not is_owner:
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
