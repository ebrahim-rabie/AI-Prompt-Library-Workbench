"""Unit tests for FR-23 DiscoveryService and DiscoveryRankingStrategy implementations."""
from datetime import datetime, timedelta

from app.models import Collection, Prompt, Rating, Tag
from app.models.enums import AccountStatus, PromptStatus, TagCategory, TargetModel
from app.services.discovery_service import DiscoveryService


def _prompt(
    db,
    owner,
    *,
    title,
    target_model=TargetModel.GENERAL,
    status=PromptStatus.PUBLISHED,
    average_rating=0,
    fork_count=0,
    created_at=None,
    tags=(),
):
    prompt = Prompt(
        owner_id=owner.id,
        title=title,
        description=f"Description for {title}",
        target_model=target_model,
        status=status,
        average_rating=average_rating,
        fork_count=fork_count,
        created_at=created_at or datetime(2026, 12, 10),
        tags=list(tags),
    )
    db.session.add(prompt)
    db.session.flush()
    return prompt


def test_trending_strategy_prefers_recent_high_engagement_and_excludes_inactive(db, make_user):
    now = datetime(2026, 12, 17, 12, 0, 0)
    author = make_user("trendauthor")
    suspended = make_user("trendsuspended")

    recent_hot = _prompt(
        db, author, title="Recent hot", average_rating=4.8, fork_count=12, created_at=now - timedelta(days=1)
    )
    old_same_stats = _prompt(
        db, author, title="Old same stats", average_rating=4.8, fork_count=12, created_at=now - timedelta(days=120)
    )
    quiet = _prompt(
        db, author, title="Quiet prompt", average_rating=1.0, fork_count=0, created_at=now - timedelta(days=2)
    )
    _prompt(db, author, title="Draft hidden", status=PromptStatus.DRAFT, fork_count=99, created_at=now)
    _prompt(db, suspended, title="Suspended hot", fork_count=99, created_at=now)
    suspended.status = AccountStatus.SUSPENDED
    db.session.commit()

    result = DiscoveryService.discover(mode="trending", now=now)
    assert result["mode"] == "trending"
    assert result["is_personalized"] is False
    assert [p.id for p in result["prompts"]] == [recent_hot.id, old_same_stats.id, quiet.id]


def test_recommended_strategy_personalizes_from_user_history_and_falls_back_for_guests(db, make_user):
    now = datetime(2026, 12, 17, 12, 0, 0)
    author = make_user("recauthor")
    learner = make_user("reclearner")

    coding = Tag(name="Coding", category=TagCategory.DOMAIN)
    writing = Tag(name="Writing", category=TagCategory.DOMAIN)
    db.session.add_all([coding, writing])
    db.session.flush()

    saved_coding = _prompt(
        db, author, title="Saved coding", target_model=TargetModel.CLAUDE, tags=[coding], average_rating=4.5
    )
    matching_rec = _prompt(
        db, author, title="Matching Claude coder", target_model=TargetModel.CLAUDE, tags=[coding], average_rating=4.2
    )
    unrelated_popular = _prompt(
        db, author, title="Unrelated writing", target_model=TargetModel.GPT, tags=[writing], average_rating=4.6, fork_count=4
    )
    own_prompt = _prompt(
        db, learner, title="Learner own prompt", target_model=TargetModel.CLAUDE, tags=[coding], average_rating=5.0
    )

    favorites = db.session.query(Collection).filter_by(user_id=learner.id, is_default=True).one()
    favorites.prompts.append(saved_coding)
    db.session.add(Rating(user_id=learner.id, prompt_id=saved_coding.id, value=5))
    db.session.commit()

    # Signed-in user gets personalized order, excluding own and already-saved prompts.
    personalized = DiscoveryService.discover(mode="recommended", user=learner, now=now)
    assert personalized["mode"] == "recommended"
    assert personalized["is_personalized"] is True
    ids = [p.id for p in personalized["prompts"]]
    assert ids[0] == matching_rec.id
    assert saved_coding.id not in ids
    assert own_prompt.id not in ids
    assert unrelated_popular.id in ids

    # Guest falls back gracefully to Trending ranking.
    guest_result = DiscoveryService.discover(mode="recommended", user=None, now=now)
    assert guest_result["is_personalized"] is False
    assert len(guest_result["prompts"]) == 4
