"""Report queue pages for administrators (FR-19, UC-17; Design Figures 10 and 15)."""
import pytest

from app.models import Prompt, Report, Review
from app.models.enums import AccountStatus, ActionType, PromptStatus, ReportReason, ReportStatus, Role
from tests.conftest import sign_in


@pytest.fixture
def admin(db, make_user):
    user = make_user("admin")
    user.role = Role.ADMINISTRATOR
    db.session.commit()
    return user


@pytest.fixture
def reported(db, make_user):
    """A published prompt by 'author' with one pending report from 'reporter'."""
    author = make_user("author")
    reporter = make_user("reporter")
    prompt = Prompt(owner_id=author.id, title="Free followers generator", status=PromptStatus.PUBLISHED)
    db.session.add(prompt)
    db.session.commit()
    report = Report(reporter_id=reporter.id, target_prompt_id=prompt.id, reason=ReportReason.SPAM,
                    details="Advertising a website")
    db.session.add(report)
    db.session.commit()
    return author, reporter, prompt, report


@pytest.mark.parametrize("method, url", [("get", "/admin/reports"), ("post", "/admin/reports/1/resolve")])
def test_report_pages_need_an_administrator(client, make_user, method, url):
    assert getattr(client, method)(url).status_code == 401

    member = make_user("member")
    sign_in(client, member.username)
    assert getattr(client, method)(url).status_code == 403


def test_queue_shows_pending_reports_with_the_three_actions(client, db, admin, reported):
    _, reporter, _, _ = reported
    sign_in(client, admin.username)

    page = client.get("/admin/reports").get_data(as_text=True)

    assert "Free followers generator" in page
    assert "Spam" in page and "Advertising a website" in page and reporter.username in page
    for action in ActionType.ALL:
        assert f'value="{action}"' in page
    assert 'name="note"' in page
    assert 'href="/admin/reports"' in client.get("/").get_data(as_text=True)  # Admin link in the navigation


def test_empty_queue_says_so(client, admin):
    sign_in(client, admin.username)

    assert "No pending reports." in client.get("/admin/reports").get_data(as_text=True)


def test_hide_content_removes_the_prompt_from_public_pages(client, db, admin, reported, make_user):
    _, _, prompt, report = reported
    sign_in(client, admin.username)

    response = client.post(f"/admin/reports/{report.id}/resolve", data={"action": ActionType.HIDE, "note": ""})

    assert response.status_code == 302 and response.headers["Location"] == "/admin/reports"
    assert db.session.get(Prompt, prompt.id).status == PromptStatus.HIDDEN
    assert db.session.get(Report, report.id).status == ReportStatus.RESOLVED

    client.post("/logout")
    assert "Free followers generator" not in client.get("/").get_data(as_text=True)
    assert client.get(f"/prompts/{prompt.id}").status_code == 404


def test_suspend_without_a_note_shows_the_error(client, db, admin, reported):
    author, _, _, report = reported
    sign_in(client, admin.username)

    response = client.post(f"/admin/reports/{report.id}/resolve", data={"action": ActionType.SUSPEND, "note": ""})

    assert response.status_code == 400
    assert "Add a note to suspend a user." in response.get_data(as_text=True)
    assert db.session.get(Report, report.id).status == ReportStatus.PENDING
    assert author.status == AccountStatus.ACTIVE


def test_suspended_owner_cannot_sign_in_any_more(client, db, admin, reported):
    author, _, prompt, report = reported
    sign_in(client, admin.username)

    client.post(f"/admin/reports/{report.id}/resolve", data={"action": ActionType.SUSPEND, "note": "Spam account"})

    assert db.session.get(Prompt, prompt.id).status == PromptStatus.HIDDEN
    client.post("/logout")
    response = sign_in(client, author.username)
    assert "This account is suspended." in response.get_data(as_text=True)


def test_hiding_a_review_removes_it_from_the_details_page(client, db, admin, make_user):
    author = make_user("author")
    reviewer = make_user("reviewer")
    prompt = Prompt(owner_id=author.id, title="Summarize an article", status=PromptStatus.PUBLISHED)
    db.session.add(prompt)
    db.session.commit()
    review = Review(user_id=reviewer.id, prompt_id=prompt.id, comment="Buy cheap followers at this link")
    db.session.add(review)
    db.session.commit()
    report = Report(reporter_id=author.id, target_review_id=review.id, reason=ReportReason.SPAM)
    db.session.add(report)
    db.session.commit()
    sign_in(client, admin.username)

    queue = client.get("/admin/reports").get_data(as_text=True)
    assert "Buy cheap followers at this link" in queue

    client.post(f"/admin/reports/{report.id}/resolve", data={"action": ActionType.HIDE})

    details = client.get(f"/prompts/{prompt.id}").get_data(as_text=True)
    assert "Buy cheap followers at this link" not in details


def test_unknown_or_resolved_report(client, db, admin, reported):
    _, _, _, report = reported
    sign_in(client, admin.username)

    assert client.post("/admin/reports/999/resolve", data={"action": ActionType.DISMISS}).status_code == 404

    client.post(f"/admin/reports/{report.id}/resolve", data={"action": ActionType.DISMISS})
    response = client.post(f"/admin/reports/{report.id}/resolve", data={"action": ActionType.HIDE},
                           follow_redirects=True)
    assert "This report was already resolved." in response.get_data(as_text=True)
