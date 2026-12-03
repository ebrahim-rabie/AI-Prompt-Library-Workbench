"""Public and owner prompt detail flows (FR-11)."""
from app.models import Prompt, PromptVariable, PromptVersion, Rating, Review, Tag
from app.models.enums import PromptStatus, ReviewStatus, TagCategory
from tests.conftest import sign_in


def _draft(db, owner, *, status=PromptStatus.DRAFT, title="Summarize an article",
           description="A useful summary", target_model="GPT", body="Summarize {{topic}}"):
    prompt = Prompt(owner=owner, status=status, title=title, description=description,
                    target_model=target_model)
    version = PromptVersion(version_number=1, template_body=body)
    prompt.versions.append(version)
    db.session.add(prompt)
    db.session.commit()
    return prompt, version


def _tag(db, name="Writing"):
    tag = Tag(name=name, category=TagCategory.TASK)
    db.session.add(tag)
    db.session.commit()
    return tag


def test_published_details_show_prompt_metadata_and_only_visible_reviews(client, db, make_user):
    owner = make_user("alice", display_name="Alice Author")
    reviewer = make_user("bob", display_name="Bob Reviewer")
    prompt, _ = _draft(db, owner, status=PromptStatus.PUBLISHED)
    version = PromptVersion(version_number=2, template_body="Summarize {{latest_topic}}")
    prompt.versions.append(version)
    prompt.average_rating = 4.5
    prompt.fork_count = 3
    tag = _tag(db)
    prompt.tags.append(tag)
    version.variables.append(PromptVariable(name="latest_topic", label="Latest subject", data_type="Text"))
    db.session.add_all([
        Rating(user=reviewer, prompt=prompt, value=5),
        Review(user=reviewer, prompt=prompt, comment="Helpful prompt", status=ReviewStatus.VISIBLE),
        Review(user=owner, prompt=prompt, comment="Hidden content", status=ReviewStatus.HIDDEN),
    ])
    db.session.commit()

    response = client.get(f"/prompts/{prompt.id}")
    page = response.get_data(as_text=True)

    assert response.status_code == 200
    for content in ("Summarize an article", "Alice Author", "A useful summary", "Writing",
                    "GPT", "Summarize {{latest_topic}}", "Latest subject", "4.5 / 5 (1 rating)",
                    "3", "Helpful prompt"):
        assert content in page
    assert "Hidden content" not in page


def test_hidden_or_archived_details_do_not_leak_to_non_owner(client, db, make_user):
    owner = make_user("alice")
    for status in (PromptStatus.HIDDEN, PromptStatus.ARCHIVED):
        prompt, _ = _draft(db, owner, status=status)
        response = client.get(f"/prompts/{prompt.id}")
        page = response.get_data(as_text=True)
        assert response.status_code == 200
        assert "Prompt not available" in page
        assert "Summarize an article" not in page
        assert "A useful summary" not in page
        if status == PromptStatus.HIDDEN:
            hidden_prompt = prompt

    sign_in(client, "alice")
    owner_page = client.get(f"/prompts/{hidden_prompt.id}").get_data(as_text=True)
    assert "Summarize an article" in owner_page
    assert "Status: Hidden" in owner_page


def test_fork_details_link_uses_generic_original_label(client, db, make_user):
    owner = make_user("alice")
    original, _ = _draft(db, owner, status=PromptStatus.HIDDEN, title="Original private title")
    fork, _ = _draft(db, owner, status=PromptStatus.PUBLISHED, title="My fork")
    fork.original = original
    db.session.commit()

    page = client.get(f"/prompts/{fork.id}").get_data(as_text=True)
    assert "View original prompt" in page
    assert "Original private title" not in page
