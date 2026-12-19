"""End-to-end app.test_client() and repository coverage tests (Bonus Item 3)."""
import json

import pytest
from sqlalchemy.exc import OperationalError

from app.models import Prompt, PromptVariable, PromptVersion, Tag, User
from app.models.enums import PromptStatus, TagCategory, TargetModel, VarType
from app.repositories.pagination import paginate_query
from app.repositories.prompt_repository import PromptRepository
from app.repositories.transaction import is_lock_error
from tests.conftest import sign_in


def _publishable_prompt(db, owner, title="Coverage Prompt", tag_name=None):
    tag = Tag(name=tag_name or title[:25], category=TagCategory.TASK)
    prompt = Prompt(
        owner_id=owner.id,
        title=title,
        description="End-to-end test prompt",
        target_model=TargetModel.GPT,
        status=PromptStatus.PUBLISHED,
        tags=[tag],
    )
    version = PromptVersion(version_number=1, template_body="Explain {{topic}}")
    version.variables.append(
        PromptVariable(name="topic", label="Topic", data_type=VarType.TEXT, is_required=True)
    )
    prompt.versions.append(version)
    db.session.add_all([tag, prompt])
    db.session.commit()
    return prompt


def test_workbench_and_preset_error_paths_via_test_client(client, db, make_user):
    alice = make_user("preset_owner")
    published = _publishable_prompt(db, alice)
    draft = Prompt(owner_id=alice.id, title="Private Draft", status=PromptStatus.DRAFT)
    draft.versions.append(PromptVersion(version_number=1, template_body="Hi"))
    db.session.add(draft)
    db.session.commit()

    # Non-JSON and missing-required-variable handling on public Workbench endpoints.
    assert client.post(
        f"/prompts/{published.id}/workbench/preview", data="not json", content_type="text/plain"
    ).status_code == 400
    assert client.post(
        f"/prompts/{published.id}/workbench/export/txt", data="not json", content_type="text/plain"
    ).status_code == 400
    export_err = client.post(f"/prompts/{published.id}/workbench/export/txt", json={"topic": ""})
    assert export_err.status_code == 400
    assert "topic" in export_err.get_json()["errors"]

    sign_in(client, "preset_owner")
    assert client.get(f"/prompts/{draft.id}/workbench/presets").status_code == 404
    assert client.get("/prompts/999999/workbench/presets").status_code == 404

    assert client.post(
        f"/prompts/{published.id}/workbench/presets", data="not json", content_type="text/plain"
    ).status_code == 400
    assert client.post(
        f"/prompts/{draft.id}/workbench/presets", json={"name": "Bad", "values": {}}
    ).status_code == 404

    invalid_preset = client.post(
        f"/prompts/{published.id}/workbench/presets", json={"name": "", "values": {}}
    )
    assert invalid_preset.status_code == 400
    assert "name" in invalid_preset.get_json()["errors"]

    assert client.delete(f"/prompts/{published.id}/workbench/presets/999999").status_code == 404


def test_follow_fork_feedback_and_collection_edge_paths_via_test_client(client, db, make_user):
    alice = make_user("edge_alice")
    bob = make_user("edge_bob")
    published = _publishable_prompt(db, alice, title="Edge Published Prompt")

    sign_in(client, "edge_bob")

    # Follow controller edge paths: missing author & unfollowing non-followed author.
    assert client.post("/authors/999999/follow").status_code == 404
    assert client.post("/authors/999999/unfollow").status_code == 404
    unfollow_idle = client.post(f"/authors/{alice.id}/unfollow", follow_redirects=True)
    assert unfollow_idle.status_code == 200
    assert "You are not following" in unfollow_idle.get_data(as_text=True)

    # Fork missing prompt returns 404.
    assert client.post("/prompts/999999/fork").status_code == 404

    # Collection missing collection & invalid collection IDs.
    assert client.get("/collections/999999").status_code == 404
    assert client.post("/collections/prompts/999999/add", data={"collection_id": "abc"}).status_code == 400

    # Feedback missing review & missing prompt on review create.
    assert client.get("/reviews/999999/edit").status_code == 404
    assert client.post("/prompts/999999/reviews", data={"comment": "At least ten chars"}).status_code == 404

    # Post a review, then hide the prompt before editing the review.
    create_resp = client.post(
        f"/prompts/{published.id}/reviews",
        data={"comment": "Very clear structure and variables."},
        follow_redirects=True,
    )
    assert create_resp.status_code == 200
    review_id = published.reviews.first().id

    published.status = PromptStatus.HIDDEN
    db.session.commit()
    assert client.post(
        f"/reviews/{review_id}/edit",
        data={"comment": "Updated comment past ten characters."},
    ).status_code == 404


def test_pagination_clamping_and_lock_error_helper(app, client, db, make_user):
    alice = make_user("page_alice")
    for idx in range(3):
        _publishable_prompt(db, alice, title=f"Paged Prompt {idx}")

    with app.app_context():
        query = Prompt.query.order_by(Prompt.id.asc())
        bad_args = paginate_query(query, page="abc", per_page="xyz")
        assert bad_args.page == 1
        assert len(bad_args.items) == 3

        clamped = paginate_query(query, page=999, per_page=0)
        assert clamped.page == 1

        multi_page = paginate_query(query, page=5, per_page=2)
        assert multi_page.page == 2
        assert PromptRepository.public_page(
            page=1, per_page=12, default_per_page=12, author_id=alice.id
        ).total == 3
        assert PromptRepository.published_count() == 3

    # Also exercise URL query string clamping through test_client.
    resp = client.get("/search?page=999")
    assert resp.status_code == 200
    assert "Paged Prompt 0" in resp.get_data(as_text=True)

    assert is_lock_error(OperationalError("stmt", {}, Exception("database is locked"))) is True
    assert is_lock_error(RuntimeError("database is locked")) is False


def test_full_test_client_journey_exercises_controllers_and_repositories(client, db, make_user):
    """Walk through auth, authoring, publishing, collections, follow, rate, and Workbench via HTTP."""
    author = make_user("journey_author")
    reader = make_user("journey_reader")

    sign_in(client, "journey_author")
    draft_resp = client.post(
        "/prompts/new",
        data={
            "title": "Code Summary",
            "description": "Summarize code cleanly",
            "target_model": TargetModel.CLAUDE,
            "template_body": "Summarize {{snippet}}",
            "var_name": ["snippet"],
            "var_label": ["Code Snippet"],
            "var_type": [VarType.TEXT],
            "var_default": [""],
            "var_required": ["on"],
        },
        follow_redirects=False,
    )
    assert draft_resp.status_code == 302
    prompt_id = int(draft_resp.headers["Location"].rsplit("/", 2)[-2])

    # Add a tag directly so publish validation passes cleanly, then publish via HTTP.
    tag = Tag(name="Summaries", category=TagCategory.TASK)
    db.session.add(tag)
    db.session.flush()
    prompt = db.session.get(Prompt, prompt_id)
    prompt.tags.append(tag)
    db.session.commit()

    pub_resp = client.post(f"/prompts/{prompt_id}/publish", follow_redirects=True)
    assert pub_resp.status_code == 200
    assert "Prompt published." in pub_resp.get_data(as_text=True)

    client.post("/logout")
    sign_in(client, "journey_reader")

    # Save into Favorites, follow author, rate, review, save/load preset, fork, and view /following.
    fav = reader.collections.filter_by(is_default=True).one()
    assert client.post(f"/collections/prompts/{prompt_id}/add", data={"collection_id": fav.id}).status_code == 302
    assert client.post(f"/authors/{author.id}/follow").status_code == 302
    following_resp = client.get("/following")
    assert following_resp.status_code == 200
    assert "Code Summary" in following_resp.get_data(as_text=True)
    assert client.post(f"/prompts/{prompt_id}/rate", data={"value": "5"}).status_code == 302
    assert client.post(f"/prompts/{prompt_id}/reviews", data={"comment": "Very clean template for daily use."}).status_code == 302

    preset_resp = client.post(
        f"/prompts/{prompt_id}/workbench/presets",
        json={"name": "Quick", "values": {"snippet": "def f(): pass"}},
    )
    assert preset_resp.status_code == 201
    preset_id = preset_resp.get_json()["preset"]["id"]
    assert client.get(f"/prompts/{prompt_id}/workbench/presets").status_code == 200

    export_resp = client.post(
        f"/prompts/{prompt_id}/workbench/export/json",
        json={"snippet": "def f(): pass"},
    )
    assert export_resp.status_code == 200
    assert json.loads(export_resp.get_data(as_text=True))["generated_text"] == "Summarize def f(): pass"

    assert client.delete(f"/prompts/{prompt_id}/workbench/presets/{preset_id}").status_code == 200
    assert client.post(f"/prompts/{prompt_id}/fork").status_code == 302
