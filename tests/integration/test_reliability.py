"""NFR-04 checks for invalid requests and version-save failures."""

from sqlalchemy.exc import OperationalError

from app.models import PromptVersion, Tag
from app.models.enums import TagCategory
from app.services.collection_service import CollectionService
from app.services.prompt_service import PromptService
from tests.conftest import sign_in


def _published_prompt(client, db, owner):
    tag = Tag(name="Writing", category=TagCategory.TASK)
    db.session.add(tag)
    db.session.commit()
    form = {
        "title": "Explain a topic",
        "description": "A short introduction",
        "target_model": "GPT",
        "template_body": "Explain {{topic}}",
        "tag_ids": [tag.id],
    }
    prompt = PromptService.create_draft(owner, **form)
    assert client.post(f"/prompts/{prompt.id}/publish").status_code == 302
    return prompt, form


def _saved_rows(db):
    """Read persisted row values for every table in the isolated test database."""
    return {
        table.name: db.session.execute(table.select().order_by(*table.primary_key.columns)).all()
        for table in db.metadata.sorted_tables
    }


def _assert_no_debug_page(response):
    page = response.get_data(as_text=True)
    assert "Traceback (most recent call last)" not in page
    assert "Werkzeug Debugger" not in page


def test_thirty_invalid_requests_are_rejected_without_changing_saved_data(client, app, db, make_user):
    owner = make_user("alice")
    other = make_user("bob")
    guest_client = app.test_client()
    other_client = app.test_client()
    assert sign_in(client, owner.username).status_code == 302
    assert sign_in(other_client, other.username).status_code == 302

    published, valid_edit = _published_prompt(client, db, owner)
    draft = PromptService.create_draft(owner, title="Unfinished draft")
    collection = CollectionService.create(owner, "Reading list")
    CollectionService.add_prompt(collection, published)
    prompt_path = f"/prompts/{published.id}"
    draft_path = f"/prompts/{draft.id}"
    collection_path = f"/collections/{collection.id}"
    remove_path = f"{collection_path}{prompt_path}/remove"
    too_many_variables = " ".join(f"{{{{v{index}}}}}" for index in range(11))

    guest_cases = [
        ("GET", "/does-not-exist", 404, {}),
        ("GET", "/logout", 405, {}),
        ("POST", "/register", 400, {"data": {}}),
        ("POST", "/login", 401, {"data": {}}),
        ("GET", "/my-prompts", 401, {}),
        ("GET", "/collections", 401, {}),
    ]
    owner_cases = [
        ("GET", "/my-prompts?tab=hidden", 404, {}),
        ("POST", "/prompts/new", 400, {"data": {"title": ""}}),
        ("POST", "/prompts/new", 400, {"data": {"title": "x" * 101}}),
        ("POST", "/prompts/new", 400, {"data": {"title": "Valid title", "description": "x" * 501}}),
        ("POST", "/prompts/new", 400, {"data": {"title": "Valid title", "target_model": "Unknown"}}),
        ("POST", "/prompts/new", 400, {"data": {"title": "Valid title", "template_body": "x" * 5001}}),
        ("POST", "/prompts/new", 400, {"data": {"title": "Valid title", "tag_ids": ["999999"]}}),
        ("POST", "/prompts/new", 400, {"data": {"title": "Valid title", "template_body": too_many_variables}}),
        ("POST", f"{prompt_path}/edit", 404, {"data": valid_edit}),
        ("POST", f"{draft_path}/delete", 400, {"data": {}}),
        ("POST", f"{draft_path}/publish", 400, {"data": {}}),
        ("POST", f"{prompt_path}/versions/new", 400, {"data": {**valid_edit, "change_note": "x" * 256}}),
        ("GET", f"{prompt_path}/versions/99", 404, {}),
        ("POST", f"{prompt_path}/versions/1/rollback", 400, {"data": {}}),
        ("POST", "/collections", 400, {"data": {"name": ""}}),
        ("POST", "/collections", 400, {"data": {"name": "Reading", "description": "x" * 256}}),
        ("POST", f"{collection_path}/rename", 400, {"data": {"name": "Changed"}}),
        ("POST", f"{collection_path}/delete", 400, {"data": {}}),
        ("POST", f"/collections{prompt_path}/add", 400, {"data": {"collection_id": "invalid"}}),
        ("POST", f"{prompt_path}/workbench/preview", 400, {"json": []}),
        ("POST", f"{prompt_path}/workbench/export/unsupported", 400, {"json": {}}),
    ]
    other_cases = [
        ("GET", f"{prompt_path}/versions", 403, {}),
        ("POST", remove_path, 403, {}),
        ("POST", f"{draft_path}/delete", 403, {"data": {"confirm": "yes"}}),
    ]

    assert len(guest_cases) + len(owner_cases) + len(other_cases) == 30
    before = _saved_rows(db)
    for requester, cases in ((guest_client, guest_cases), (client, owner_cases), (other_client, other_cases)):
        for method, path, expected_status, options in cases:
            response = requester.open(path, method=method, **options)
            assert response.status_code == expected_status, f"{method} {path} ({options.keys()})"
            _assert_no_debug_page(response)
    assert _saved_rows(db) == before


def test_failed_version_save_preserves_history_and_shows_a_safe_error(client, db, make_user, monkeypatch):
    owner = make_user("alice")
    assert sign_in(client, owner.username).status_code == 302
    prompt, form = _published_prompt(client, db, owner)
    prompt_id = prompt.id
    edit_url = f"/prompts/{prompt_id}/versions/new"
    assert client.post(edit_url, data={**form, "template_body": "Version two {{topic}}"}).status_code == 302
    before = _saved_rows(db)

    def fail_commit():
        db.session.flush()
        assert db.session.scalar(db.select(PromptVersion.id).where(
            PromptVersion.prompt_id == prompt_id, PromptVersion.version_number == 3,
        )) is not None
        raise OperationalError("COMMIT", {}, RuntimeError("simulated version database failure"))

    with monkeypatch.context() as failure:
        failure.setattr(db.session, "commit", fail_commit)
        response = client.post(edit_url, data={
            **form, "title": "Unsaved title", "template_body": "Version three {{audience}}",
        })
    assert response.status_code == 503
    page = response.get_data(as_text=True)
    assert "Error 503" in page and "simulated version database failure" not in page
    _assert_no_debug_page(response)

    db.session.remove()
    assert _saved_rows(db) == before
    history = client.get(f"/prompts/{prompt_id}/versions")
    assert history.status_code == 200
    assert 'id="selected-version">Version 2</h2>' in history.get_data(as_text=True)


HUGE = "99999999999999999999"  # larger than any database integer


def test_huge_page_numbers_and_ids_never_cause_a_server_error(client, db, make_user):
    """A page or id too large for the database gives a normal page or 404, never 500 (NFR-04)."""
    member = make_user("member")
    admin = make_user("admin")
    admin.role = "Administrator"
    db.session.commit()
    sign_in(client, "member")
    _published_prompt(client, db, member)
    client.post("/logout")

    # Out-of-range pages show the last page, as smaller out-of-range numbers already did.
    for url in [f"/search?page={HUGE}", f"/discover?page={HUGE}", f"/users/member?page={HUGE}"]:
        response = client.get(url)
        assert response.status_code == 200, url
        _assert_no_debug_page(response)
    assert "Explain a topic" in client.get(f"/search?page={HUGE}").get_data(as_text=True)

    sign_in(client, "member")
    for url in [f"/following?page={HUGE}", f"/notifications?page={HUGE}", f"/prompts/{HUGE}", f"/collections/{HUGE}"]:
        assert client.get(url).status_code in (200, 404), url

    client.post("/logout")
    sign_in(client, "admin")
    for url in [f"/admin/reports/{HUGE}/resolve", f"/admin/tags/{HUGE}/rename", f"/admin/tags/{HUGE}/delete"]:
        assert client.post(url, data={"action": "Dismiss", "name": "Renamed"}).status_code == 404, url
