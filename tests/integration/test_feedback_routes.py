"""Feedback route tests."""
from datetime import timedelta

from markupsafe import escape

from app.models import Prompt, PromptVersion, Rating, Review
from app.models.enums import PromptStatus, Role
from app.utils import utcnow
from tests.conftest import sign_in


def _published_prompt(db, owner, *, status=PromptStatus.PUBLISHED, title="Summarize an article"):
    prompt = Prompt(
        owner=owner,
        status=status,
        title=title,
        description="A useful summary",
        target_model="GPT",
    )
    prompt.versions.append(PromptVersion(version_number=1, template_body="Summarize {{topic}}"))
    db.session.add(prompt)
    db.session.commit()
    return prompt


def test_rate_route_requires_login_and_blocks_owner_even_with_empty_body(client, db, make_user):
    owner = make_user("alice")
    prompt = _published_prompt(db, owner)

    assert client.post(f"/prompts/{prompt.id}/rate", data={"value": "5"}).status_code == 401
    assert client.post(f"/prompts/{prompt.id}/rate").status_code == 401

    sign_in(client, "alice")
    assert client.post(f"/prompts/{prompt.id}/rate").status_code == 403
    assert client.post(f"/prompts/{prompt.id}/rate", data={"value": "5"}).status_code == 403
    assert Rating.query.count() == 0


def test_rate_route_creates_updates_and_displays_average(client, db, make_user):
    owner = make_user("alice")
    make_user("bob")
    make_user("carol")
    prompt = _published_prompt(db, owner)

    sign_in(client, "bob")
    first = client.post(f"/prompts/{prompt.id}/rate", data={"value": "3"}, follow_redirects=True)
    page = first.get_data(as_text=True)
    assert first.status_code == 200
    assert "Rated 3 stars." in page
    assert "3.0 / 5 (1 rating)" in page

    second = client.post(f"/prompts/{prompt.id}/rate", data={"value": "5"}, follow_redirects=True)
    page = second.get_data(as_text=True)
    assert second.status_code == 200
    assert "Rating updated to 5 stars." in page
    assert "5.0 / 5 (1 rating)" in page

    client.post("/logout")
    sign_in(client, "carol")
    third = client.post(f"/prompts/{prompt.id}/rate", data={"value": "4"}, follow_redirects=True)
    page = third.get_data(as_text=True)
    assert third.status_code == 200
    assert "4.5 / 5 (2 ratings)" in page


def test_rate_route_rejects_invalid_value_and_unavailable_prompts(client, db, make_user):
    owner = make_user("alice")
    make_user("bob")
    published = _published_prompt(db, owner)
    draft = _published_prompt(db, owner, status=PromptStatus.DRAFT, title="Private draft")

    sign_in(client, "bob")
    bad = client.post(f"/prompts/{published.id}/rate", data={"value": "9"})
    assert bad.status_code == 400
    assert "Choose a rating between 1 and 5 stars." in bad.get_data(as_text=True)

    assert client.post(f"/prompts/{draft.id}/rate", data={"value": "4"}).status_code == 404
    assert client.post("/prompts/99999999999/rate", data={"value": "4"}).status_code == 404


def test_owner_sees_disabled_rating_controls_and_no_review_form(client, db, make_user):
    owner = make_user("alice")
    prompt = _published_prompt(db, owner)
    sign_in(client, "alice")

    page = client.get(f"/prompts/{prompt.id}").get_data(as_text=True)
    assert "You cannot rate your own prompt." in page
    assert "Authors cannot review their own prompts." in page
    assert f'action="/prompts/{prompt.id}/rate"' not in page
    assert f'action="/prompts/{prompt.id}/reviews"' not in page


def test_review_lifecycle_create_newest_first_edit_and_delete(client, db, make_user):
    owner = make_user("alice")
    bob = make_user("bob", display_name="Bob Reviewer")
    carol = make_user("carol", display_name="Carol Critic")
    prompt = _published_prompt(db, owner)

    older = Review(
        user_id=carol.id,
        prompt_id=prompt.id,
        comment="Earlier review from Carol.",
        created_at=utcnow() - timedelta(days=2),
    )
    db.session.add(older)
    db.session.commit()

    sign_in(client, "bob")
    created = client.post(
        f"/prompts/{prompt.id}/reviews",
        data={"comment": "Very clear template with well-named variables."},
        follow_redirects=True,
    )
    page = created.get_data(as_text=True)
    assert created.status_code == 200
    assert "Review posted." in page
    assert page.index("Very clear template") < page.index("Earlier review from Carol.")
    assert "Bob Reviewer" in page

    review = Review.query.filter_by(user_id=bob.id, prompt_id=prompt.id).one()

    dup = client.post(
        f"/prompts/{prompt.id}/reviews",
        data={"comment": "Attempting a second review on the same prompt."},
    )
    assert dup.status_code == 400
    assert "You have already reviewed this prompt." in dup.get_data(as_text=True)

    edit_page = client.get(f"/reviews/{review.id}/edit")
    assert edit_page.status_code == 200
    assert f'action="/reviews/{review.id}/edit"' in edit_page.get_data(as_text=True)

    edited = client.post(
        f"/reviews/{review.id}/edit",
        data={"comment": "Updated review after prompt v2 improvements."},
        follow_redirects=True,
    )
    page = edited.get_data(as_text=True)
    assert edited.status_code == 200
    assert "Review updated." in page
    assert "Updated review after prompt v2 improvements." in page
    assert "Edited" in page

    deleted = client.post(f"/reviews/{review.id}/delete", follow_redirects=True)
    page = deleted.get_data(as_text=True)
    assert deleted.status_code == 200
    assert "Review deleted." in page
    assert "Updated review after prompt v2 improvements." not in page
    assert f'action="/prompts/{prompt.id}/reviews"' in page


def test_review_routes_enforce_auth_ownership_and_xss_escaping(client, db, make_user):
    owner = make_user("alice")
    bob = make_user("bob")
    carol = make_user("carol")
    admin = make_user("admin")
    admin.role = Role.ADMINISTRATOR
    prompt = _published_prompt(db, owner)
    review = Review(user_id=bob.id, prompt_id=prompt.id, comment="Original Bob review.")
    db.session.add(review)
    db.session.commit()

    # Signed out -> 401
    assert client.post(f"/prompts/{prompt.id}/reviews").status_code == 401
    assert client.get(f"/reviews/{review.id}/edit").status_code == 401
    assert client.post(f"/reviews/{review.id}/edit").status_code == 401
    assert client.post(f"/reviews/{review.id}/delete").status_code == 401

    # Prompt owner cannot review own prompt -> 403
    sign_in(client, "alice")
    assert client.post(f"/prompts/{prompt.id}/reviews").status_code == 403
    client.post("/logout")

    # Another member and even an admin cannot edit or delete Bob's review -> 403
    for username in ("carol", "admin"):
        sign_in(client, username)
        assert client.get(f"/reviews/{review.id}/edit").status_code == 403
        assert client.post(f"/reviews/{review.id}/edit", data={"comment": "Hijacked review text"}).status_code == 403
        assert client.post(f"/reviews/{review.id}/delete").status_code == 403
        client.post("/logout")

    # XSS in both rejected edit form (400) and saved review (200) is escaped as text.
    sign_in(client, "bob")
    short_xss = "<script>"
    bad_edit = client.post(f"/reviews/{review.id}/edit", data={"comment": short_xss})
    assert bad_edit.status_code == 400
    bad_page = bad_edit.get_data(as_text=True)
    assert short_xss not in bad_page
    assert str(escape(short_xss)) in bad_page

    valid_xss = "<script>alert(1)</script> helpful review"
    ok_edit = client.post(f"/reviews/{review.id}/edit", data={"comment": valid_xss}, follow_redirects=True)
    ok_page = ok_edit.get_data(as_text=True)
    assert ok_edit.status_code == 200
    assert "<script>alert(1)</script>" not in ok_page
    assert str(escape(valid_xss)) in ok_page


def test_feedback_posts_require_csrf_when_enabled(app, client, db, make_user):
    owner = make_user("alice")
    bob = make_user("bob")
    prompt = _published_prompt(db, owner)
    review = Review(user_id=bob.id, prompt_id=prompt.id, comment="A valid review for CSRF check.")
    db.session.add(review)
    db.session.commit()

    sign_in(client, "bob")
    app.config["WTF_CSRF_ENABLED"] = True

    assert client.post(f"/prompts/{prompt.id}/rate", data={"value": "5"}).status_code == 400
    assert client.post(f"/prompts/{prompt.id}/reviews", data={"comment": "No CSRF token here."}).status_code == 400
    assert client.post(f"/reviews/{review.id}/edit", data={"comment": "No CSRF edit token."}).status_code == 400
    assert client.post(f"/reviews/{review.id}/delete").status_code == 400
