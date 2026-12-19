"""FollowService - author following, follower counts, profiles, and following feed."""

from ..models import Follow
from ..repositories.follow_repository import FollowRepository
from ..repositories.prompt_repository import PromptRepository
from ..repositories.transaction import ConstraintViolation, transaction
from ..repositories.user_repository import UserRepository
from .errors import AuthorNotAvailable, ForbiddenActionError
from .notification_service import NotificationService
from .search_service import SearchService


class FollowService:
    """Manage author follow relationships and build the personalized Following feed."""

    DEFAULT_PER_PAGE = 12

    @staticmethod
    def get_author_by_id(author_id, *, allow_suspended=False):
        """Return the User for ``author_id`` or raise AuthorNotAvailable."""
        author = UserRepository.get(author_id)
        if author is None or (not allow_suspended and author.is_suspended):
            raise AuthorNotAvailable()
        return author

    @staticmethod
    def get_author_by_username(username):
        """Return the active User matching ``username`` case-insensitively, or None."""
        cleaned = (username or "").strip().lower()
        if not cleaned:
            return None
        author = UserRepository.by_username(cleaned)
        if author is None or author.is_suspended:
            return None
        return author

    @staticmethod
    def is_following(follower, author_id):
        """Return True when ``follower`` currently follows ``author_id``."""
        if follower is None or follower.id == author_id:
            return False
        return FollowRepository.find(follower.id, author_id) is not None

    @staticmethod
    def follower_count(author_id):
        """Count active followers for ``author_id``."""
        return FollowRepository.follower_count(author_id)

    @staticmethod
    def following_count(user_id):
        """Count active authors followed by ``user_id``."""
        return FollowRepository.following_count(user_id)

    @staticmethod
    def follow_author(follower, author_id):
        """Create a follow link from ``follower`` to ``author_id``.

        Returns ``(author, created)``. Raises AuthorNotAvailable when the target
        does not exist or is suspended, and ForbiddenActionError on self-follow.
        """
        author = FollowService.get_author_by_id(author_id)
        if follower.id == author.id:
            raise ForbiddenActionError("You cannot follow yourself.")

        existing = FollowRepository.find(follower.id, author.id)
        if existing is not None:
            return author, False

        link = Follow(follower_id=follower.id, author_id=author.id)
        try:
            with transaction():
                FollowRepository.add(link)
                NotificationService.on_follow(author, follower)
        except ConstraintViolation:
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

        existing = FollowRepository.find(follower.id, author.id)
        if existing is None:
            return author, False

        with transaction():
            FollowRepository.delete(existing)
        return author, True

    @staticmethod
    def list_followed_authors(follower):
        """Return active authors followed by ``follower``, ordered alphabetically."""
        if follower is None:
            return []
        return FollowRepository.followed_authors(follower.id)

    @staticmethod
    def get_following_feed(follower, *, page=1, per_page=DEFAULT_PER_PAGE):
        """Return paginated published prompts by active authors that ``follower`` follows."""
        return PromptRepository.public_page(
            follower_id=follower.id, page=page, per_page=per_page, default_per_page=FollowService.DEFAULT_PER_PAGE
        )

    @staticmethod
    def get_author_profile(username, *, viewer=None, page=1, per_page=DEFAULT_PER_PAGE):
        """Return profile data and paginated published prompts for ``username``, or None."""
        author = FollowService.get_author_by_username(username)
        if author is None:
            return None

        prompts_page = PromptRepository.public_page(
            author_id=author.id, page=page, per_page=per_page, default_per_page=FollowService.DEFAULT_PER_PAGE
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
