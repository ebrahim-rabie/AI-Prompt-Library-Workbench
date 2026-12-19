"""Unit tests for FollowService (Bonus FR-24)."""
from datetime import datetime

import pytest

from app.models import Prompt
from app.models.enums import AccountStatus, PromptStatus, TargetModel
from app.services.errors import AuthorNotAvailable, ForbiddenActionError
from app.services.follow_service import FollowService


def test_follow_and_unfollow_author_updates_counts_and_is_idempotent(db, make_user):
    alice = make_user("alice")
    bob = make_user("bob")

    author, created = FollowService.follow_author(bob, alice.id)
    assert author.id == alice.id
    assert created is True
    assert FollowService.is_following(bob, alice.id) is True
    assert FollowService.follower_count(alice.id) == 1
    assert FollowService.following_count(bob.id) == 1

    # Duplicate follow is a safe no-op.
    _, created_again = FollowService.follow_author(bob, alice.id)
    assert created_again is False
    assert FollowService.follower_count(alice.id) == 1

    # Unfollow removes the relationship cleanly and repeating returns False.
    _, removed = FollowService.unfollow_author(bob, alice.id)
    assert removed is True
    assert FollowService.is_following(bob, alice.id) is False
    assert FollowService.follower_count(alice.id) == 0
    assert FollowService.unfollow_author(bob, alice.id) == (alice, False)


def test_cannot_follow_or_unfollow_self_or_missing_or_suspended_author(db, make_user):
    alice = make_user("alice")
    bob = make_user("bob")
    suspended = make_user("suspended_author")
    suspended.status = AccountStatus.SUSPENDED
    db.session.commit()

    with pytest.raises(ForbiddenActionError):
        FollowService.follow_author(alice, alice.id)
    with pytest.raises(ForbiddenActionError):
        FollowService.unfollow_author(alice, alice.id)
    with pytest.raises(AuthorNotAvailable):
        FollowService.follow_author(bob, 999_999)
    with pytest.raises(AuthorNotAvailable):
        FollowService.follow_author(bob, suspended.id)
    with pytest.raises(AuthorNotAvailable):
        FollowService.unfollow_author(bob, 999_999)


def test_following_feed_shows_only_published_prompts_from_active_followed_authors(db, make_user):
    reader = make_user("reader")
    followed_active = make_user("followed_active")
    followed_suspended = make_user("followed_suspended")
    unfollowed = make_user("unfollowed")

    FollowService.follow_author(reader, followed_active.id)
    FollowService.follow_author(reader, followed_suspended.id)

    older = Prompt(
        owner_id=followed_active.id,
        title="Older Published Prompt",
        target_model=TargetModel.GPT,
        status=PromptStatus.PUBLISHED,
        created_at=datetime(2026, 12, 1),
    )
    newer = Prompt(
        owner_id=followed_active.id,
        title="Newer Published Prompt",
        target_model=TargetModel.CLAUDE,
        status=PromptStatus.PUBLISHED,
        created_at=datetime(2026, 12, 10),
    )
    draft = Prompt(
        owner_id=followed_active.id,
        title="Secret Draft",
        status=PromptStatus.DRAFT,
    )
    hidden = Prompt(
        owner_id=followed_active.id,
        title="Hidden Prompt",
        status=PromptStatus.HIDDEN,
    )
    suspended_prompt = Prompt(
        owner_id=followed_suspended.id,
        title="Suspended Owner Prompt",
        status=PromptStatus.PUBLISHED,
    )
    other_prompt = Prompt(
        owner_id=unfollowed.id,
        title="Unfollowed Author Prompt",
        status=PromptStatus.PUBLISHED,
    )
    db.session.add_all([older, newer, draft, hidden, suspended_prompt, other_prompt])
    db.session.commit()

    followed_suspended.status = AccountStatus.SUSPENDED
    db.session.commit()

    feed = FollowService.get_following_feed(reader)
    assert [prompt.id for prompt in feed.items] == [newer.id, older.id]
    assert [author.id for author in FollowService.list_followed_authors(reader)] == [followed_active.id]
    assert FollowService.following_count(reader.id) == 1


def test_author_profile_hides_drafts_and_suspended_accounts(db, make_user):
    author = make_user("writer", display_name="Writer")
    viewer = make_user("viewer")
    published = Prompt(owner_id=author.id, title="Public Guide", status=PromptStatus.PUBLISHED)
    draft = Prompt(owner_id=author.id, title="Private Notes", status=PromptStatus.DRAFT)
    db.session.add_all([published, draft])
    db.session.commit()

    FollowService.follow_author(viewer, author.id)
    profile = FollowService.get_author_profile("WRITER", viewer=viewer)
    assert profile is not None
    assert profile["author"].id == author.id
    assert [p.id for p in profile["prompts_page"].items] == [published.id]
    assert profile["follower_count"] == 1
    assert profile["is_following"] is True

    author.status = AccountStatus.SUSPENDED
    db.session.commit()
    assert FollowService.get_author_profile("writer", viewer=viewer) is None
