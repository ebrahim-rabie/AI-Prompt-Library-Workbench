"""Integration tests for FR-25 In-app Notifications."""
import pytest

from app.models import Notification, Prompt, PromptVersion, Report, Review
from app.models.enums import NotificationKind, PromptStatus, ReportReason, Role
from app.repositories import notification_repository
from app.services.notification_service import PER_PAGE
from tests.conftest import sign_in


@pytest.fixture
def people(db, make_user):
    """Alice publishes a prompt; Bob and Carol are other members; Dana is an administrator."""
    alice = make_user("alice", display_name="Alice")
    bob = make_user("bob", display_name="Bob")
    carol = make_user("carol", display_name="Carol")
    dana = make_user("dana", display_name="Dana")
    dana.role = Role.ADMINISTRATOR
    prompt = Prompt(owner=alice, status=PromptStatus.PUBLISHED, title="Bug Triage", description="Sorts bugs")
    prompt.versions.append(PromptVersion(version_number=1, template_body="Triage {{bug}}"))
    db.session.add(prompt)
    db.session.commit()
    return {"alice": alice, "bob": bob, "carol": carol, "dana": dana, "prompt": prompt}


def _notifications(db, user):
    return db.session.query(Notification).filter_by(recipient_id=user.id).order_by(Notification.id).all()


def test_fork_rating_review_and_follow_notify_the_author(client, db, people):
    alice, bob, prompt = people["alice"], people["bob"], people["prompt"]
    sign_in(client, "bob")

    client.post(f"/prompts/{prompt.id}/fork")
    client.post(f"/prompts/{prompt.id}/rate", data={"value": "4"})
    client.post(f"/prompts/{prompt.id}/reviews", data={"comment": "Clear and quick to use."})
    client.post(f"/authors/{alice.id}/follow")

    notes = _notifications(db, alice)
    assert [n.kind for n in notes] == [
        NotificationKind.FORK, NotificationKind.RATING, NotificationKind.REVIEW, NotificationKind.FOLLOW,
    ]
    assert [n.message for n in notes] == [
        "Bob forked your prompt “Bug Triage”.",
        "Bob rated your prompt “Bug Triage” 4/5.",
        "Bob reviewed your prompt “Bug Triage”.",
        "Bob started following you.",
    ]
    assert all(n.actor_id == bob.id and not n.is_read for n in notes)
    assert [n.prompt_id for n in notes] == [prompt.id, prompt.id, prompt.id, None]
    assert _notifications(db, bob) == []  # the person acting is never notified


def test_changing_a_rating_or_following_again_does_not_repeat_the_notice(client, db, people):
    alice, prompt = people["alice"], people["prompt"]
    sign_in(client, "bob")
    client.post(f"/prompts/{prompt.id}/rate", data={"value": "3"})
    client.post(f"/prompts/{prompt.id}/rate", data={"value": "5"})
    client.post(f"/authors/{alice.id}/follow")
    client.post(f"/authors/{alice.id}/follow")

    assert [n.kind for n in _notifications(db, alice)] == [NotificationKind.RATING, NotificationKind.FOLLOW]


def test_refused_actions_create_no_notification(client, db, people):
    alice, prompt = people["alice"], people["prompt"]
    sign_in(client, "bob")
    client.post(f"/prompts/{prompt.id}/rate", data={"value": "9"})  # invalid rating
    client.post(f"/prompts/{prompt.id}/reviews", data={"comment": "short"})  # too short
    client.post("/logout")
    sign_in(client, "alice")
    client.post(f"/prompts/{prompt.id}/fork")  # own prompt
    assert _notifications(db, alice) == []


def test_notification_is_saved_in_the_same_transaction_as_the_action(client, db, people, monkeypatch):
    """If the notification cannot be saved, the fork is rolled back too."""
    prompt = people["prompt"]

    def fail(_record):
        raise RuntimeError("notification store unavailable")

    monkeypatch.setattr(notification_repository.NotificationRepository, "add", staticmethod(fail))
    sign_in(client, "bob")
    with pytest.raises(RuntimeError):
        client.post(f"/prompts/{prompt.id}/fork")

    db.session.rollback()
    assert db.session.get(Prompt, prompt.id).fork_count == 0
    assert db.session.query(Prompt).filter_by(owner_id=people["bob"].id).count() == 0


@pytest.mark.parametrize("action, outcome", [
    ("Dismiss", "no rule was broken, so the content stays"),
    ("Hide", "action was taken"),
])
def test_resolving_a_report_tells_each_reporter_once(client, db, people, action, outcome):
    prompt = people["prompt"]
    for reporter in (people["bob"], people["carol"]):
        db.session.add(Report(reporter_id=reporter.id, target_prompt_id=prompt.id, reason=ReportReason.SPAM))
    db.session.commit()
    first_report = db.session.query(Report).order_by(Report.id).first()

    sign_in(client, "dana")
    assert client.post(f"/admin/reports/{first_report.id}/resolve", data={"action": action}).status_code == 302

    for reporter in (people["bob"], people["carol"]):
        notes = _notifications(db, reporter)
        assert len(notes) == 1
        assert notes[0].kind == NotificationKind.REPORT_RESOLVED
        assert notes[0].message == f"Your report about the prompt “Bug Triage” was reviewed: {outcome}."
        assert notes[0].actor_id is None  # the administrator is not named to the reporter
    assert _notifications(db, people["alice"]) == []


def test_page_badge_open_and_mark_all_read(client, db, people):
    alice, prompt = people["alice"], people["prompt"]
    sign_in(client, "bob")
    client.post(f"/prompts/{prompt.id}/rate", data={"value": "5"})
    client.post(f"/authors/{alice.id}/follow")

    client.post("/logout")
    sign_in(client, "alice")
    page = client.get("/notifications").get_data(as_text=True)
    assert 'aria-label="Notifications, 2 unread"' in page
    assert page.index("Bob started following you.") < page.index("Bob rated your prompt")  # newest first
    assert page.count("notification--unread") == 2

    rating_note, follow_note = _notifications(db, alice)
    resp = client.post(f"/notifications/{rating_note.id}/read", data={"next": f"/prompts/{prompt.id}"})
    assert resp.status_code == 302 and resp.headers["Location"].endswith(f"/prompts/{prompt.id}")
    assert db.session.get(Notification, rating_note.id).is_read is True
    assert 'aria-label="Notifications, 1 unread"' in client.get("/notifications").get_data(as_text=True)

    # An address outside the site is ignored.
    resp = client.post(f"/notifications/{follow_note.id}/read", data={"next": "https://evil.example/"})
    assert resp.headers["Location"].endswith("/notifications")

    client.post("/notifications/read-all")
    page = client.get("/notifications").get_data(as_text=True)
    assert "notification--unread" not in page and "nav-badge" not in page


def test_other_users_notifications_are_protected(client, db, people):
    sign_in(client, "bob")
    client.post(f"/authors/{people['alice'].id}/follow")
    note = _notifications(db, people["alice"])[0]

    assert client.post(f"/notifications/{note.id}/read").status_code == 403
    assert client.post("/notifications/999999/read").status_code == 404
    client.post("/notifications/read-all")  # marks only Bob's own
    assert db.session.get(Notification, note.id).is_read is False
    assert "Bob started following you." not in client.get("/notifications").get_data(as_text=True)


def test_names_and_titles_are_shown_as_plain_text(client, db, people, make_user):
    make_user("mallory", display_name="<script>alert(1)</script>")
    sign_in(client, "mallory")
    client.post(f"/authors/{people['alice'].id}/follow")

    client.post("/logout")
    sign_in(client, "alice")
    page = client.get("/notifications").get_data(as_text=True)
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt; started following you." in page


def test_empty_state_and_pagination(client, db, people):
    alice = people["alice"]
    client.post("/logout")
    sign_in(client, "alice")
    page = client.get("/notifications").get_data(as_text=True)
    assert "No notifications yet" in page and "nav-badge" not in page

    db.session.add_all([
        Notification(recipient_id=alice.id, kind=NotificationKind.FOLLOW, message=f"Notice {i:02d}")
        for i in range(PER_PAGE + 1)
    ])
    db.session.commit()
    first = client.get("/notifications").get_data(as_text=True)
    second = client.get("/notifications?page=2").get_data(as_text=True)
    assert f"Notice {PER_PAGE:02d}" in first and "Notice 00" not in first
    assert "Notice 00" in second and f"Notice {PER_PAGE:02d}" not in second
    assert f'aria-label="Notifications, {PER_PAGE + 1} unread"' in first


def test_visitors_see_no_notifications_link(client, people):
    assert "Notifications" not in client.get("/faq").get_data(as_text=True)
    assert client.get("/notifications").status_code == 401


def test_repeating_an_action_does_not_flood_the_author(client, db, people):
    """Unfollow + follow or delete + review again adds nothing while the first notice is unread."""
    alice, prompt = people["alice"], people["prompt"]
    sign_in(client, "bob")
    for _ in range(3):
        client.post(f"/authors/{alice.id}/follow")
        client.post(f"/authors/{alice.id}/unfollow")
    client.post(f"/prompts/{prompt.id}/reviews", data={"comment": "First version of my review."})
    review_id = db.session.query(Review).filter_by(user_id=people["bob"].id).one().id
    client.post(f"/reviews/{review_id}/delete")
    client.post(f"/prompts/{prompt.id}/reviews", data={"comment": "Second version of my review."})

    assert [n.kind for n in _notifications(db, alice)] == [NotificationKind.FOLLOW, NotificationKind.REVIEW]

    # Once Alice has read them, a new follow is news again.
    client.post("/logout")
    sign_in(client, "alice")
    client.post("/notifications/read-all")
    client.post("/logout")
    sign_in(client, "bob")
    client.post(f"/authors/{alice.id}/follow")
    assert [n.kind for n in _notifications(db, alice)][-1] == NotificationKind.FOLLOW
    assert len(_notifications(db, alice)) == 3
