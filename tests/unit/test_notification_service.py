"""Unit tests for NotificationService (Bonus FR-25)."""
import pytest

from app.models import Notification, Prompt, Report, Review
from app.models.enums import ActionType, NotificationKind, PromptStatus, ReportReason
from app.services.errors import ForbiddenActionError, NotificationNotFound
from app.services.notification_service import PER_PAGE, NotificationService


@pytest.fixture
def alice_prompt(db, make_user):
    alice = make_user("alice", display_name="Alice")
    prompt = Prompt(owner=alice, status=PromptStatus.PUBLISHED, title="Bug Triage")
    db.session.add(prompt)
    db.session.commit()
    return alice, prompt


def _count(db, user):
    return db.session.query(Notification).filter_by(recipient_id=user.id).count()


def test_event_methods_join_the_callers_transaction_and_never_commit(db, make_user, alice_prompt):
    alice, prompt = alice_prompt
    bob = make_user("bob", display_name="Bob")

    NotificationService.on_review(prompt, bob)
    assert _count(db, alice) == 1  # visible inside the transaction
    db.session.rollback()
    assert _count(db, alice) == 0  # gone with the caller's rollback


def test_nobody_is_notified_about_their_own_action(db, alice_prompt):
    alice, prompt = alice_prompt
    assert NotificationService.on_rating(prompt, alice, 5) is None
    assert NotificationService.on_follow(alice, alice) is None
    db.session.commit()
    assert _count(db, alice) == 0


def test_messages_snapshot_names_titles_and_values(db, make_user, alice_prompt):
    alice, prompt = alice_prompt
    bob = make_user("bob", display_name="Bob")

    fork = NotificationService.on_fork(prompt, bob)
    rating = NotificationService.on_rating(prompt, bob, 4)
    follow = NotificationService.on_follow(alice, bob)
    db.session.commit()

    assert (fork.kind, fork.message, fork.prompt_id) == (
        NotificationKind.FORK, "Bob forked your prompt “Bug Triage”.", prompt.id)
    assert rating.message == "Bob rated your prompt “Bug Triage” 4/5."
    assert (follow.kind, follow.prompt_id, follow.actor_id) == (NotificationKind.FOLLOW, None, bob.id)

    prompt.title = "Renamed"
    db.session.commit()
    assert db.session.get(Notification, fork.id).message == "Bob forked your prompt “Bug Triage”."


def test_a_repeat_while_unread_is_skipped_but_counts_again_once_read(db, make_user, alice_prompt):
    alice, prompt = alice_prompt
    bob = make_user("bob", display_name="Bob")
    carol = make_user("carol", display_name="Carol")

    assert NotificationService.on_follow(alice, bob) is not None
    assert NotificationService.on_follow(alice, bob) is None          # same person, still unread
    assert NotificationService.on_follow(alice, carol) is not None    # someone else is news
    assert NotificationService.on_review(prompt, bob) is not None     # another kind is news
    db.session.commit()
    assert _count(db, alice) == 3

    NotificationService.mark_all_read(alice)
    assert NotificationService.on_follow(alice, bob) is not None
    db.session.commit()
    assert _count(db, alice) == 4


def test_each_reporter_is_told_once_without_naming_the_administrator(db, make_user, alice_prompt):
    alice, prompt = alice_prompt
    bob = make_user("bob", display_name="Bob")
    carol = make_user("carol", display_name="Carol")
    review = Review(user_id=carol.id, prompt_id=prompt.id, comment="A review worth reporting.")
    db.session.add(review)
    db.session.commit()
    on_prompt = Report(reporter_id=bob.id, target_prompt_id=prompt.id, reason=ReportReason.SPAM)
    on_review = Report(reporter_id=alice.id, target_review_id=review.id, reason=ReportReason.OTHER)
    db.session.add_all([on_prompt, on_review])
    db.session.commit()

    created = NotificationService.on_reports_resolved([on_prompt, on_prompt, on_review], ActionType.SUSPEND)
    db.session.commit()

    assert [n.recipient_id for n in created] == [bob.id, alice.id]
    assert created[0].message == "Your report about the prompt “Bug Triage” was reviewed: action was taken."
    assert created[1].message == "Your report about a review on “Bug Triage” was reviewed: action was taken."
    assert all(n.actor_id is None and n.kind == NotificationKind.REPORT_RESOLVED for n in created)

    dismissed = NotificationService.on_reports_resolved([on_prompt], ActionType.DISMISS)
    assert dismissed[0].message.endswith("no rule was broken, so the content stays.")


def test_mark_read_checks_the_recipient(db, make_user, alice_prompt):
    alice, _prompt = alice_prompt
    bob = make_user("bob", display_name="Bob")
    note = NotificationService.on_follow(alice, bob)
    db.session.commit()

    with pytest.raises(NotificationNotFound):
        NotificationService.mark_read(alice, 999_999)
    with pytest.raises(ForbiddenActionError):
        NotificationService.mark_read(bob, note.id)
    assert db.session.get(Notification, note.id).is_read is False

    assert NotificationService.mark_read(alice, note.id).is_read is True
    assert NotificationService.mark_read(alice, note.id).is_read is True  # reading again is harmless
    assert NotificationService.unread_count(alice) == 0


def test_unread_count_mark_all_read_and_pages_belong_to_one_user(db, make_user, alice_prompt):
    alice, _prompt = alice_prompt
    bob = make_user("bob", display_name="Bob")
    db.session.add_all(
        [Notification(recipient_id=alice.id, kind=NotificationKind.FOLLOW, message=f"Notice {i:02d}")
         for i in range(PER_PAGE + 1)]
        + [Notification(recipient_id=bob.id, kind=NotificationKind.FOLLOW, message="Bob's own")]
    )
    db.session.commit()

    assert NotificationService.unread_count(alice) == PER_PAGE + 1
    first, second = NotificationService.list_for(alice, 1), NotificationService.list_for(alice, 2)
    assert len(first.items) == PER_PAGE and len(second.items) == 1
    assert first.items[0].message == f"Notice {PER_PAGE:02d}"  # newest first
    assert second.items[0].message == "Notice 00"

    assert NotificationService.mark_all_read(alice) == PER_PAGE + 1
    assert NotificationService.mark_all_read(alice) == 0
    assert NotificationService.unread_count(bob) == 1
