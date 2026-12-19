"""Public home search and pagination (FR-09)."""
from datetime import datetime
from html import unescape
import re
from urllib.parse import parse_qs, urlparse

from app.models import Prompt, Rating, Tag
from app.models.enums import AccountStatus, PromptStatus, TagCategory, TargetModel


def _prompt(db, owner, *, title, description="", status=PromptStatus.PUBLISHED,
            created_at=None, tags=(), average_rating=0, fork_count=0, target_model=None):
    prompt = Prompt(
        owner_id=owner.id,
        title=title,
        description=description,
        target_model=target_model,
        status=status,
        created_at=created_at or datetime(2026, 1, 1),
        average_rating=average_rating,
        fork_count=fork_count,
        tags=list(tags),
    )
    db.session.add(prompt)
    db.session.flush()
    return prompt


def test_home_lists_newest_published_prompts_only(client, db, make_user):
    owner = make_user("searchowner")
    older = _prompt(db, owner, title="Older published", created_at=datetime(2026, 1, 1))
    newer = _prompt(db, owner, title="Newer published", created_at=datetime(2026, 1, 2))
    hidden = _prompt(db, owner, title="Hidden result", status=PromptStatus.HIDDEN)
    db.session.commit()

    response = client.get("/")
    page = response.get_data(as_text=True)

    assert response.status_code == 200
    assert page.index(newer.title) < page.index(older.title)
    assert hidden.title not in page
    assert "2 published prompts found" in page


def test_home_search_matches_title_description_and_tags_case_insensitively(client, db, make_user):
    owner = make_user("keywordowner")
    title_match = _prompt(db, owner, title="NEEDLE in title")
    description_match = _prompt(db, owner, title="Description match", description="A Needle here")
    tag = Tag(name="Needle Tag", category=TagCategory.TASK)
    tag_match = _prompt(db, owner, title="Tag match", tags=(tag,))
    _prompt(db, owner, title="Unrelated prompt", status=PromptStatus.PUBLISHED)
    db.session.commit()

    response = client.get("/?q=needle")
    page = response.get_data(as_text=True)

    assert response.status_code == 200
    assert title_match.title in page
    assert description_match.title in page
    assert tag_match.title in page
    assert "Unrelated prompt" not in page
    assert 'value="needle"' in page


def test_home_cards_show_prompt_metadata_and_rating_count(client, db, make_user):
    owner = make_user("cardowner", display_name="Prompt Author")
    rater = make_user("cardrater")
    prompt = _prompt(
        db,
        owner,
        title="Card prompt",
        description="Card description",
        tags=(Tag(name="Writing", category=TagCategory.TASK),),
        average_rating=4.5,
        fork_count=3,
    )
    db.session.add_all([
        Rating(user_id=owner.id, prompt_id=prompt.id, value=4),
        Rating(user_id=rater.id, prompt_id=prompt.id, value=5),
    ])
    db.session.commit()

    page = client.get("/").get_data(as_text=True)

    assert prompt.title in page
    assert prompt.description in page
    assert "Prompt Author" in page
    assert "Writing" in page
    assert "4.5" in page
    assert "Ratings</dt><dd>2" in page
    assert "Forks</dt><dd>3" in page


def test_home_prompt_title_links_to_prompt_details(client, db, make_user):
    owner = make_user("detaillinkowner")
    prompt = _prompt(db, owner, title="Open prompt details")
    db.session.commit()

    page = client.get("/").get_data(as_text=True)

    assert f'<a href="/prompts/{prompt.id}">{prompt.title}</a>' in page


def test_pagination_keeps_search_query_and_shows_empty_state(client, db, make_user):
    owner = make_user("paginationowner")
    for index in range(13):
        _prompt(db, owner, title=f"Needle prompt {index:02d}")
    db.session.commit()

    first_page = client.get("/?q=needle")
    first_html = first_page.get_data(as_text=True)
    next_href = re.search(r'<a class="pagination__step" href="([^"]+)" rel="next">', first_html).group(1)
    next_query = parse_qs(urlparse(unescape(next_href)).query)

    assert len([index for index in range(13) if f"Needle prompt {index:02d}" in first_html]) == 12
    assert next_query == {"q": ["needle"], "page": ["2"]}
    assert "No prompts found" in client.get("/?q=absent").get_data(as_text=True)


def test_home_login_and_faq_navigation_still_works(client):
    home = client.get("/")
    login = client.get("/login")
    faq = client.get("/faq")

    assert home.status_code == login.status_code == faq.status_code == 200
    assert 'href="/faq"' in home.get_data(as_text=True)
    assert 'href="/login"' in home.get_data(as_text=True)


def test_search_path_shows_the_same_results_as_home(client, db, make_user):
    owner = make_user("searchpath")
    _prompt(db, owner, title="Needle in search path")
    db.session.commit()

    response = client.get("/search?q=needle")

    assert response.status_code == 200
    assert "Needle in search path" in response.get_data(as_text=True)


def test_filter_and_sort_narrow_and_order_results(client, db, make_user):
    owner = make_user("filterroute")
    coding = Tag(name="Coding", category=TagCategory.DOMAIN)
    writing = Tag(name="Writing", category=TagCategory.DOMAIN)
    db.session.add_all([coding, writing])
    db.session.flush()

    match_low_forks = _prompt(
        db,
        owner,
        title="Claude coder alpha",
        target_model=TargetModel.CLAUDE,
        tags=(coding,),
        average_rating=4.5,
        fork_count=2,
        created_at=datetime(2026, 1, 2),
    )
    match_high_forks = _prompt(
        db,
        owner,
        title="Claude coder beta",
        target_model=TargetModel.CLAUDE,
        tags=(coding,),
        average_rating=4.2,
        fork_count=10,
        created_at=datetime(2026, 1, 1),
    )
    _prompt(
        db,
        owner,
        title="Claude low rating",
        target_model=TargetModel.CLAUDE,
        tags=(coding,),
        average_rating=3.2,
        fork_count=50,
    )
    _prompt(
        db,
        owner,
        title="GPT coder",
        target_model=TargetModel.GPT,
        tags=(coding,),
        average_rating=4.9,
        fork_count=50,
    )
    _prompt(
        db,
        owner,
        title="Claude writer",
        target_model=TargetModel.CLAUDE,
        tags=(writing,),
        average_rating=4.9,
        fork_count=50,
    )
    db.session.commit()

    response = client.get(f"/?model=Claude&tag={coding.id}&min_rating=4&sort=most_forked")
    page = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "2 published prompts found" in page
    assert page.index(match_high_forks.title) < page.index(match_low_forks.title)
    assert "Claude low rating" not in page
    assert "GPT coder" not in page
    assert "Claude writer" not in page
    assert "Clear filters" in page


def test_empty_filtered_results_show_clear_filters_button(client, db, make_user):
    owner = make_user("emptyfilter")
    coding = Tag(name="Coding", category=TagCategory.DOMAIN)
    db.session.add(coding)
    db.session.flush()
    _prompt(db, owner, title="GPT prompt", target_model=TargetModel.GPT, tags=(coding,), average_rating=4.5)
    db.session.commit()

    response = client.get(f"/?model=Claude&tag={coding.id}&min_rating=4&sort=most_forked")
    page = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "No prompts found" in page
    assert 'href="/">Clear filters</a>' in page


def test_pagination_preserves_combined_filter_and_sort_parameters(client, db, make_user):
    owner = make_user("filterpage")
    coding = Tag(name="Coding", category=TagCategory.DOMAIN)
    review = Tag(name="Code Review", category=TagCategory.TASK)
    db.session.add_all([coding, review])
    db.session.flush()
    for index in range(13):
        _prompt(
            db,
            owner,
            title=f"Claude review {index:02d}",
            target_model=TargetModel.CLAUDE,
            tags=(coding, review),
            average_rating=4.5,
            fork_count=index,
        )
    db.session.commit()

    response = client.get(
        f"/?q=review&tag={coding.id}&tag={review.id}&model=Claude&min_rating=4&sort=highest_rated"
    )
    html = response.get_data(as_text=True)
    next_href = re.search(r'<a class="pagination__step" href="([^"]+)" rel="next">', html).group(1)
    next_query = parse_qs(urlparse(unescape(next_href)).query)

    assert response.status_code == 200
    assert next_query == {
        "q": ["review"],
        "tag": [str(coding.id), str(review.id)],
        "model": ["Claude"],
        "min_rating": ["4"],
        "sort": ["highest_rated"],
        "page": ["2"],
    }


def test_search_hides_prompts_from_suspended_authors(client, db, make_user):
    active = make_user("activeuser")
    suspended = make_user("suspendeduser")
    _prompt(db, active, title="Active visible prompt")
    _prompt(db, suspended, title="Suspended hidden prompt")
    suspended.status = AccountStatus.SUSPENDED
    db.session.commit()

    page = client.get("/").get_data(as_text=True)

    assert "Active visible prompt" in page
    assert "Suspended hidden prompt" not in page
