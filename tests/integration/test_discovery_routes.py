"""Integration tests for FR-23 Discover (Trending & Recommended) routes."""
from datetime import datetime

from app.models import Prompt, Rating, Tag
from app.models.enums import PromptStatus, TagCategory, TargetModel
from tests.conftest import sign_in


def test_discover_page_renders_trending_and_recommended_tabs(client, db, make_user):
    author = make_user("disc_author")
    member = make_user("disc_member")
    coding = Tag(name="Coding", category=TagCategory.DOMAIN)
    writing = Tag(name="Writing", category=TagCategory.DOMAIN)
    db.session.add_all([coding, writing])
    db.session.flush()

    p_code_1 = Prompt(
        owner_id=author.id,
        title="Code Audit Template",
        description="Audit Python code",
        target_model=TargetModel.CLAUDE,
        status=PromptStatus.PUBLISHED,
        average_rating=4.8,
        fork_count=10,
        created_at=datetime(2026, 12, 16),
        tags=[coding],
    )
    p_code_2 = Prompt(
        owner_id=author.id,
        title="Refactor Assistant",
        description="Refactor modules",
        target_model=TargetModel.CLAUDE,
        status=PromptStatus.PUBLISHED,
        average_rating=4.4,
        fork_count=2,
        created_at=datetime(2026, 12, 15),
        tags=[coding],
    )
    p_write = Prompt(
        owner_id=author.id,
        title="Essay Polisher",
        description="Polish essays",
        target_model=TargetModel.GPT,
        status=PromptStatus.PUBLISHED,
        average_rating=4.0,
        fork_count=1,
        created_at=datetime(2026, 12, 14),
        tags=[writing],
    )
    db.session.add_all([p_code_1, p_code_2, p_write])
    db.session.flush()
    db.session.add(Rating(user_id=member.id, prompt_id=p_code_1.id, value=5))
    db.session.commit()

    # Guest can open Trending and Recommended (falls back to Trending with sign-in hint).
    trending_resp = client.get("/discover")
    trending_html = trending_resp.get_data(as_text=True)
    assert trending_resp.status_code == 200
    assert "Trending" in trending_html
    assert f'<a href="/prompts/{p_code_1.id}">Code Audit Template</a>' in trending_html

    guest_rec = client.get("/discover?tab=recommended").get_data(as_text=True)
    assert "Sign in" in guest_rec

    # Signed-in user with rating history sees personalized recommendations.
    sign_in(client, "disc_member")
    member_rec = client.get("/discover?tab=recommended")
    member_html = member_rec.get_data(as_text=True)
    assert member_rec.status_code == 200
    assert "Ranked for you" in member_html
    assert member_html.index("Refactor Assistant") < member_html.index("Essay Polisher")
