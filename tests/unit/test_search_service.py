"""Unit tests for SearchService filtering, sorting, and visibility (FR-09, FR-10, FR-19)."""
from datetime import datetime

import pytest

from app.models import Prompt, Rating, Tag
from app.models.enums import AccountStatus, PromptStatus, TagCategory, TargetModel
from app.services.errors import PromptNotAvailable
from app.services.search_service import (
    SORT_HIGHEST_RATED,
    SORT_MOST_FORKED,
    SORT_NEWEST,
    SearchService,
)


def _prompt(
    db,
    owner,
    *,
    title,
    description="",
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
        description=description,
        target_model=target_model,
        status=status,
        average_rating=average_rating,
        fork_count=fork_count,
        created_at=created_at or datetime(2026, 1, 1),
        tags=list(tags),
    )
    db.session.add(prompt)
    db.session.flush()
    return prompt


def test_filter_by_multiple_tags_narrows_results_with_and_semantics(db, make_user):
    owner = make_user("tagfilter")
    coding = Tag(name="Coding", category=TagCategory.DOMAIN)
    review = Tag(name="Code Review", category=TagCategory.TASK)
    writing = Tag(name="Writing", category=TagCategory.DOMAIN)
    db.session.add_all([coding, review, writing])
    db.session.flush()

    both = _prompt(db, owner, title="Both tags", tags=[coding, review])
    only_coding = _prompt(db, owner, title="Only coding", tags=[coding])
    _prompt(db, owner, title="Only writing", tags=[writing])
    db.session.commit()

    single = SearchService.search_published(tag_ids=[coding.id])
    assert {p.id for p in single.items} == {both.id, only_coding.id}

    narrowed = SearchService.search_published(tag_ids=[coding.id, review.id])
    assert [p.id for p in narrowed.items] == [both.id]


def test_filter_by_target_model_and_min_rating(db, make_user):
    owner = make_user("modelfilter")
    claude_high = _prompt(db, owner, title="Claude 4.5", target_model=TargetModel.CLAUDE, average_rating=4.5)
    claude_mid = _prompt(db, owner, title="Claude 3.0", target_model=TargetModel.CLAUDE, average_rating=3.0)
    _prompt(db, owner, title="Claude 2.5", target_model=TargetModel.CLAUDE, average_rating=2.5)
    _prompt(db, owner, title="GPT 4.9", target_model=TargetModel.GPT, average_rating=4.9)
    db.session.commit()

    three_plus = SearchService.search_published(target_model=TargetModel.CLAUDE, min_rating=3)
    assert {p.id for p in three_plus.items} == {claude_high.id, claude_mid.id}

    four_plus = SearchService.search_published(target_model=TargetModel.CLAUDE, min_rating=4)
    assert [p.id for p in four_plus.items] == [claude_high.id]


def test_sort_options_newest_highest_rated_and_most_forked(db, make_user):
    owner = make_user("sortowner")
    oldest_top_rated = _prompt(
        db, owner, title="Top rated", average_rating=4.9, fork_count=1, created_at=datetime(2026, 1, 1)
    )
    mid_most_forked = _prompt(
        db, owner, title="Most forked", average_rating=3.5, fork_count=15, created_at=datetime(2026, 1, 2)
    )
    newest_plain = _prompt(
        db, owner, title="Newest plain", average_rating=2.0, fork_count=0, created_at=datetime(2026, 1, 3)
    )
    db.session.commit()

    newest = SearchService.search_published(sort=SORT_NEWEST)
    assert [p.id for p in newest.items] == [newest_plain.id, mid_most_forked.id, oldest_top_rated.id]

    rated = SearchService.search_published(sort=SORT_HIGHEST_RATED)
    assert [p.id for p in rated.items] == [oldest_top_rated.id, mid_most_forked.id, newest_plain.id]

    forked = SearchService.search_published(sort=SORT_MOST_FORKED)
    assert [p.id for p in forked.items] == [mid_most_forked.id, oldest_top_rated.id, newest_plain.id]


def test_invalid_filter_and_sort_inputs_fall_back_safely(db, make_user):
    owner = make_user("fallbackowner")
    prompt = _prompt(db, owner, title="Safe fallback prompt", target_model=TargetModel.GEMINI, average_rating=2.0)
    db.session.commit()

    results = SearchService.search_published(
        tag_ids=["bad", -5, 9_999_999_999],
        target_model="UnknownModel",
        min_rating="99",
        sort="sql_injection; DROP TABLE prompts;",
    )
    assert [p.id for p in results.items] == [prompt.id]


def test_suspended_author_prompts_are_excluded_from_search_and_public_details(db, make_user):
    active = make_user("activeauthor")
    suspended = make_user("suspendedauthor")
    visible = _prompt(db, active, title="Visible prompt")
    hidden_by_suspension = _prompt(db, suspended, title="Suspended author prompt")
    suspended.status = AccountStatus.SUSPENDED
    db.session.commit()

    results = SearchService.search_published()
    assert [p.id for p in results.items] == [visible.id]

    with pytest.raises(PromptNotAvailable):
        SearchService.get_prompt_details(hidden_by_suspension.id, viewer=None)


def test_rating_counts_for_batches_counts_in_one_lookup(db, make_user):
    owner = make_user("countowner")
    r1 = make_user("rater1")
    r2 = make_user("rater2")
    p1 = _prompt(db, owner, title="Prompt with two ratings")
    p2 = _prompt(db, owner, title="Prompt with no ratings")
    db.session.add_all([
        Rating(user_id=r1.id, prompt_id=p1.id, value=5),
        Rating(user_id=r2.id, prompt_id=p1.id, value=4),
    ])
    db.session.commit()

    counts = SearchService.rating_counts_for([p1, p2])
    assert counts == {p1.id: 2}
    assert SearchService.rating_counts_for([]) == {}
