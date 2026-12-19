"""FollowController - public author profiles, follow toggles, and Following feed."""

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from ...middleware.auth import AuthMiddleware
from ...services.errors import AuthorNotAvailable, ForbiddenActionError
from ...services.follow_service import FollowService
from ...services.search_service import SearchService
from ...utils import safe_next_url
from .. import AUTHOR_URL

follow_bp = Blueprint("follows", __name__)


@follow_bp.get("/users/<username>")
def author_profile(username):
    """Display an active author's public profile and published prompts."""
    profile = FollowService.get_author_profile(
        username,
        viewer=g.get("user"),
        page=request.args.get("page", 1),
    )
    if profile is None:
        return render_template("community/author_profile.html", unavailable=True), 404
    return render_template("community/author_profile.html", unavailable=False, **profile)


@follow_bp.get("/following")
@AuthMiddleware.require_login
def following_feed():
    """Display published prompts from authors the signed-in user follows."""
    feed_page = FollowService.get_following_feed(g.user, page=request.args.get("page", 1))
    followed_authors = FollowService.list_followed_authors(g.user)
    rating_counts = SearchService.rating_counts_for(feed_page.items)
    return render_template(
        "community/following.html",
        feed_page=feed_page,
        followed_authors=followed_authors,
        rating_counts=rating_counts,
    )


@follow_bp.post(f"{AUTHOR_URL}/follow")
@AuthMiddleware.require_login
def follow_author(author_id):
    """Follow an active author."""
    try:
        author, created = FollowService.follow_author(g.user, author_id)
    except AuthorNotAvailable:
        abort(404)
    except ForbiddenActionError:
        abort(403)

    if created:
        flash(f"Following {author.display_name}.", "success")
    else:
        flash(f"You are already following {author.display_name}.", "info")
    destination = safe_next_url(request.form.get("next", "")) or url_for(
        "follows.author_profile", username=author.username
    )
    return redirect(destination)


@follow_bp.post(f"{AUTHOR_URL}/unfollow")
@AuthMiddleware.require_login
def unfollow_author(author_id):
    """Stop following an author."""
    try:
        author, removed = FollowService.unfollow_author(g.user, author_id)
    except AuthorNotAvailable:
        abort(404)
    except ForbiddenActionError:
        abort(403)

    if removed:
        flash(f"Unfollowed {author.display_name}.", "info")
    else:
        flash(f"You are not following {author.display_name}.", "info")
    default_target = (
        url_for("follows.following_feed")
        if author.is_suspended
        else url_for("follows.author_profile", username=author.username)
    )
    destination = safe_next_url(request.form.get("next", "")) or default_target
    return redirect(destination)
