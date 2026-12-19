"""FollowService - author following, follower counts, profiles, and following feed."""

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import contains_eager, selectinload

from ..extensions import db
from ..models import Follow, Prompt, User
from ..models.enums import AccountStatus, PromptStatus
from ..utils import paginate_query
from .errors import AuthorNotAvailable, ForbiddenActionError
from .search_service import SearchService


class FollowService:
    """Manage author follow relationships and build the personalized Following feed."""

    DEFAULT_PER_PAGE = 12

    @staticmethod
    def get_author_by_id(author_id, *, allow_suspended=False):
        """Return the User for ``author_id`` or raise AuthorNotAvailable."""
        author = db.session.get(User, author_id)
        if author is None or (not allow_suspended and author.is_suspended):
            raise AuthorNotAvailable()
        return author

    @staticmethod
    def get_author_by_username(username):
        """Return the active User matching ``username`` case-insensitively, or None."""
        cleaned = (username or "").strip().lower()
        if not cleaned:
            return None
        author = User.query.filter(func.lower(User.username) == cleaned).first()
        if author is None or author.is_suspended:
            return None
        return author

    @staticmethod
    def is_following(follower, author_id):
        """Return True when ``follower`` currently follows ``author_id``."""
        if follower is None or follower.id == author_id:
            return False
        return (
            Follow.query.filter_by(follower_id=follower.id, author_id=author_id).first()
            is not None
        )

    @staticmethod
    def follower_count(author_id):
        """Count active followers for ``author_id``."""
        return (
            Follow.query
            .join(User, Follow.follower_id == User.id)
            .filter(Follow.author_id == author_id, User.status == AccountStatus.ACTIVE)
            .count()
        )

    @staticmethod
    def following_count(user_id):
        """Count active authors followed by ``user_id``."""
        return (
            Follow.query
            .join(User, Follow.author_id == User.id)
            .filter(Follow.follower_id == user_id, User.status == AccountStatus.ACTIVE)
            .count()
        )

    @staticmethod
    def follow_author(follower, author_id):
        """Create a follow link from ``follower`` to ``author_id``.

        Returns ``(author, created)``. Raises AuthorNotAvailable when the target
        does not exist or is suspended, and ForbiddenActionError on self-follow.
        """
        author = FollowService.get_author_by_id(author_id)
        if follower.id == author.id:
            raise ForbiddenActionError("You cannot follow yourself.")

        existing = Follow.query.filter_by(follower_id=follower.id, author_id=author.id).first()
        if existing is not None:
            return author, False

        link = Follow(follower_id=follower.id, author_id=author.id)
        db.session.add(link)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return author, False
        return author, True

    @staticmethod
    def unfollow_author(follower, author_id):
        """Remove a follow link from ``follower`` to ``author_id``.

        Returns ``(author, removed)``. Raises AuthorNotAvailable when the target
        does not exist, and ForbiddenActionError on self-unfollow.
        """
        author = FollowService.get_author_by_id(author_id, allow_suspended=True)
        if follower.id == author.id:
            raise ForbiddenActionError("You cannot unfollow yourself.")

        existing = Follow.query.filter_by(follower_id=follower.id, author_id=author.id).first()
        if existing is None:
            return author, False

        db.session.delete(existing)
        db.session.commit()
        return author, True

    @staticmethod
    def list_followed_authors(follower):
        """Return active authors followed by ``follower``, ordered alphabetically."""
        if follower is None:
            return []
        return (
            User.query
            .join(Follow, Follow.author_id == User.id)
            .filter(Follow.follower_id == follower.id, User.status == AccountStatus.ACTIVE)
            .order_by(func.lower(User.display_name).asc(), User.id.asc())
            .all()
        )

    @staticmethod
    def get_following_feed(follower, *, page=1, per_page=DEFAULT_PER_PAGE):
        """Return paginated published prompts by active authors that ``follower`` follows."""
        query = (
            Prompt.query
            .join(Prompt.owner)
            .join(Follow, Follow.author_id == Prompt.owner_id)
            .filter(
                Follow.follower_id == follower.id,
                Prompt.status == PromptStatus.PUBLISHED,
                User.status == AccountStatus.ACTIVE,
            )
            .options(contains_eager(Prompt.owner), selectinload(Prompt.tags))
            .order_by(Prompt.created_at.desc(), Prompt.id.desc())
        )
        return paginate_query(query, page=page, per_page=per_page, default_per_page=FollowService.DEFAULT_PER_PAGE)

    @staticmethod
    def get_author_profile(username, *, viewer=None, page=1, per_page=DEFAULT_PER_PAGE):
        """Return profile data and paginated published prompts for ``username``, or None."""
        author = FollowService.get_author_by_username(username)
        if author is None:
            return None

        prompts_query = (
            Prompt.query
            .filter(
                Prompt.owner_id == author.id,
                Prompt.status == PromptStatus.PUBLISHED,
            )
            .options(selectinload(Prompt.owner), selectinload(Prompt.tags))
            .order_by(Prompt.created_at.desc(), Prompt.id.desc())
        )
        prompts_page = paginate_query(
            prompts_query, page=page, per_page=per_page, default_per_page=FollowService.DEFAULT_PER_PAGE
        )
        return {
            "author": author,
            "prompts_page": prompts_page,
            "rating_counts": SearchService.rating_counts_for(prompts_page.items),
            "follower_count": FollowService.follower_count(author.id),
            "following_count": FollowService.following_count(author.id),
            "is_following": FollowService.is_following(viewer, author.id),
            "is_self": viewer is not None and viewer.id == author.id,
        }
