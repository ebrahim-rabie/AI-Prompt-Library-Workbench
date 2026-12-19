"""Integration tests for FR-24 Follow Authors & Following Feed routes."""
from datetime import datetime

from app.models import Follow, Prompt
from app.models.enums import AccountStatus, PromptStatus
from tests.conftest import sign_in


def test_author_profile_page_is_public_and_returns_404_when_missing_or_suspended(client, db, make_user):
    author = make_user("aria", display_name="Aria Vance")
    author.bio = "Writes concise debugging prompts."
    published = Prompt(owner_id=author.id, title="Root Cause Checklist", status=PromptStatus.PUBLISHED)
    draft = Prompt(owner_id=author.id, title="Unpublished Idea", status=PromptStatus.DRAFT)
    db.session.add_all([published, draft])
    db.session.commit()

    resp = client.get("/users/aria")
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert "Aria Vance" in html
    assert "@aria" in html
    assert "Writes concise debugging prompts." in html
    assert "Root Cause Checklist" in html
    assert "Unpublished Idea" not in html
    assert "Sign in to follow" in html

    assert client.get("/users/does-not-exist").status_code == 404

    author.status = AccountStatus.SUSPENDED
    db.session.commit()
    assert client.get("/users/aria").status_code == 404


def test_follow_unfollow_flow_and_following_feed(client, db, make_user):
    alice = make_user("alice", display_name="Alice")
    bob = make_user("bob", display_name="Bob")
    carol = make_user("carol", display_name="Carol")

    alice_prompt = Prompt(
        owner_id=alice.id,
        title="Alice Architecture Prompt",
        status=PromptStatus.PUBLISHED,
        created_at=datetime(2026, 12, 12),
    )
    carol_prompt = Prompt(
        owner_id=carol.id,
        title="Carol Prompt",
        status=PromptStatus.PUBLISHED,
        created_at=datetime(2026, 12, 11),
    )
    db.session.add_all([alice_prompt, carol_prompt])
    db.session.commit()

    sign_in(client, "bob")

    # Initially Following feed is empty.
    empty_feed = client.get("/following")
    assert empty_feed.status_code == 200
    assert "You are not following any authors yet" in empty_feed.get_data(as_text=True)

    # Prompt details page links to author profile and shows Follow form.
    detail_html = client.get(f"/prompts/{alice_prompt.id}").get_data(as_text=True)
    assert 'href="/users/alice"' in detail_html
    assert f'action="/authors/{alice.id}/follow"' in detail_html

    # Following Alice redirects back cleanly and populates /following feed.
    follow_resp = client.post(
        f"/authors/{alice.id}/follow",
        data={"next": f"/prompts/{alice_prompt.id}"},
        follow_redirects=True,
    )
    assert follow_resp.status_code == 200
    assert "Following Alice." in follow_resp.get_data(as_text=True)
    assert "1 follower" in follow_resp.get_data(as_text=True)
    assert db.session.query(Follow).filter_by(follower_id=bob.id, author_id=alice.id).count() == 1

    feed_resp = client.get("/following")
    feed_html = feed_resp.get_data(as_text=True)
    assert feed_resp.status_code == 200
    assert "Alice Architecture Prompt" in feed_html
    assert "Carol Prompt" not in feed_html

    # External open-redirect targets in `next` are ignored.
    open_redir = client.post(
        f"/authors/{alice.id}/follow",
        data={"next": "https://evil.example/phish"},
        follow_redirects=False,
    )
    assert open_redir.status_code == 302
    assert open_redir.headers["Location"].endswith("/users/alice")

    # Unfollowing Alice removes her prompts from /following.
    unfollow_resp = client.post(
        f"/authors/{alice.id}/unfollow",
        data={"next": "/following"},
        follow_redirects=True,
    )
    unfollow_html = unfollow_resp.get_data(as_text=True)
    assert unfollow_resp.status_code == 200
    assert "Unfollowed Alice." in unfollow_html
    assert "Alice Architecture Prompt" not in unfollow_html
    assert db.session.query(Follow).count() == 0
