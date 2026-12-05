"""Public home search and pagination (FR-09)."""
from datetime import datetime
from html import unescape
import re
from urllib.parse import parse_qs, urlparse

from app.models import Prompt, Rating, Tag
from app.models.enums import PromptStatus, TagCategory


def _prompt(db, owner, *, title, description="", status=PromptStatus.PUBLISHED,
            created_at=None, tags=(), average_rating=0, fork_count=0):
    prompt = Prompt(
        owner_id=owner.id,
        title=title,
        description=description,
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
