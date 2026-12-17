"""Report route and visibility tests."""
from markupsafe import escape

from app.models import Prompt, PromptVersion, Report, Review
from app.models.enums import AccountStatus, PromptStatus, ReportReason, ReportStatus, ReviewStatus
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


def test_report_routes_enforce_login_ownership_and_unavailable_targets(client, db, make_user):
    owner = make_user("alice")
    reviewer = make_user("bob")
    make_user("carol")
    published = _published_prompt(db, owner)
    draft = _published_prompt(db, owner, status=PromptStatus.DRAFT, title="Private draft")
    review = Review(user_id=reviewer.id, prompt_id=published.id, comment="Review for access check.")
    hidden_review = Review(
        user_id=owner.id,
        prompt_id=published.id,
        comment="Hidden review text.",
        status=ReviewStatus.HIDDEN,
    )
    db.session.add_all([review, hidden_review])
    db.session.commit()

    # Signed out -> 401
    assert client.post(f"/prompts/{published.id}/report").status_code == 401
    assert client.post(f"/reviews/{review.id}/report").status_code == 401

    # Owner cannot report own prompt -> 403 (even with empty body)
    sign_in(client, "alice")
    assert client.post(f"/prompts/{published.id}/report").status_code == 403
    client.post("/logout")

    # Reviewer cannot report own review -> 403 (even with empty body)
    sign_in(client, "bob")
    assert client.post(f"/reviews/{review.id}/report").status_code == 403
    client.post("/logout")

    # Non-published prompt, hidden review, and huge IDs -> 404
    sign_in(client, "carol")
    assert client.post(f"/prompts/{draft.id}/report", data={"reason": ReportReason.SPAM}).status_code == 404
    assert client.post(f"/reviews/{hidden_review.id}/report", data={"reason": ReportReason.SPAM}).status_code == 404
    assert client.post("/prompts/99999999999/report", data={"reason": ReportReason.SPAM}).status_code == 404
    assert client.post("/reviews/99999999999/report", data={"reason": ReportReason.SPAM}).status_code == 404


def test_report_prompt_flow_confirmation_duplicate_and_anonymity(client, db, make_user):
    owner = make_user("alice", display_name="Alice Author")
    make_user("bob", display_name="Bob SecretReporter")
    prompt = _published_prompt(db, owner)

    sign_in(client, "bob")
    response = client.post(
        f"/prompts/{prompt.id}/report",
        data={"reason": ReportReason.SPAM, "details": "Promotional link inside template"},
        follow_redirects=True,
    )
    page = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "Report submitted." in page
    assert "You reported this prompt." in page

    saved = Report.query.one()
    assert saved.status == ReportStatus.PENDING
    assert saved.reason == ReportReason.SPAM
    assert saved.target_prompt_id == prompt.id

    dup = client.post(
        f"/prompts/{prompt.id}/report",
        data={"reason": ReportReason.OTHER, "details": "Reporting twice"},
    )
    assert dup.status_code == 400
    assert "You have already reported this prompt." in dup.get_data(as_text=True)
    assert Report.query.count() == 1

    client.post("/logout")
    sign_in(client, "alice")
    owner_page = client.get(f"/prompts/{prompt.id}").get_data(as_text=True)
    assert "Bob SecretReporter" not in owner_page
    assert "Promotional link inside template" not in owner_page
    assert "You reported this prompt." not in owner_page
    assert f'action="/prompts/{prompt.id}/report"' not in owner_page


def test_report_review_flow_and_duplicate_block(client, db, make_user):
    owner = make_user("alice")
    reviewer = make_user("bob", display_name="Bob Reviewer")
    make_user("carol", display_name="Carol Reporter")
    prompt = _published_prompt(db, owner)
    review = Review(user_id=reviewer.id, prompt_id=prompt.id, comment="A review that breaks rules.")
    db.session.add(review)
    db.session.commit()

    sign_in(client, "carol")
    response = client.post(
        f"/reviews/{review.id}/report",
        data={"reason": ReportReason.INAPPROPRIATE, "details": "Offensive wording"},
        follow_redirects=True,
    )
    page = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "Report submitted." in page
    assert "Reported" in page

    dup = client.post(
        f"/reviews/{review.id}/report",
        data={"reason": ReportReason.SPAM},
    )
    assert dup.status_code == 400
    assert "You have already reported this review." in dup.get_data(as_text=True)
    assert Report.query.count() == 1

    client.post("/logout")
    sign_in(client, "bob")
    reviewer_page = client.get(f"/prompts/{prompt.id}").get_data(as_text=True)
    assert "Carol Reporter" not in reviewer_page
    assert "Offensive wording" not in reviewer_page
    assert f'action="/reviews/{review.id}/report"' not in reviewer_page


def test_report_validation_errors_escape_user_text_and_require_csrf(app, client, db, make_user):
    owner = make_user("alice")
    reviewer = make_user("bob")
    make_user("carol")
    prompt = _published_prompt(db, owner)
    review = Review(user_id=reviewer.id, prompt_id=prompt.id, comment="Review for XSS report check.")
    db.session.add(review)
    db.session.commit()

    sign_in(client, "carol")
    xss_details = "<script>alert(1)</script> details"
    bad_prompt = client.post(
        f"/prompts/{prompt.id}/report",
        data={"reason": "Invalid", "details": xss_details},
    )
    assert bad_prompt.status_code == 400
    prompt_page = bad_prompt.get_data(as_text=True)
    assert "<script>alert(1)</script>" not in prompt_page
    assert str(escape(xss_details)) in prompt_page
    assert "Choose a report reason." in prompt_page

    bad_review = client.post(
        f"/reviews/{review.id}/report",
        data={"reason": ReportReason.OTHER, "details": xss_details + ("x" * 300)},
    )
    assert bad_review.status_code == 400
    review_page = bad_review.get_data(as_text=True)
    assert "<script>alert(1)</script>" not in review_page
    assert "Keep details to 300 characters or fewer." in review_page

    app.config["WTF_CSRF_ENABLED"] = True
    assert client.post(f"/prompts/{prompt.id}/report", data={"reason": ReportReason.SPAM}).status_code == 400
    assert client.post(f"/reviews/{review.id}/report", data={"reason": ReportReason.SPAM}).status_code == 400


def test_suspended_owner_prompt_is_hidden_from_details_page(client, db, make_user):
    owner = make_user("alice")
    make_user("bob")
    prompt = _published_prompt(db, owner, status=PromptStatus.PUBLISHED, title="Suspended author prompt")

    owner.status = AccountStatus.SUSPENDED
    db.session.commit()

    missing = client.get("/prompts/987654")
    guest_view = client.get(f"/prompts/{prompt.id}")
    assert guest_view.status_code == 404
    assert guest_view.get_data(as_text=True) == missing.get_data(as_text=True)

    sign_in(client, "bob")
    member_view = client.get(f"/prompts/{prompt.id}")
    assert member_view.status_code == 404
    assert "Suspended author prompt" not in member_view.get_data(as_text=True)
