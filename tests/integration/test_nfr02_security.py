"""NFR-02 Security, tested the way the SRS (section 3.4) says it will be tested.

(a) Passwords are stored only as salted hashes: inspect the stored values of 5 test accounts.
(b) The server checks the role on every page and action: call every protected action
    without signing in and with a wrong role; each call gets 401 or 403.
(c) Text typed by users is shown as plain text: enter <script>alert(1)</script> in the
    title, text and review fields, open the pages, and no script runs.

The route table below lists every URL of the application with the rule that protects it.
A new route makes test_every_route_has_an_access_rule fail until it is added here, so
part (b) keeps covering the whole application as features are added.
"""
import re

import pytest
from markupsafe import escape

from app.models import (
    Collection, Notification, Prompt, PromptVariable, PromptVersion, Report, Review, Tag, User, WorkbenchPreset,
)
from app.models.enums import NotificationKind, PromptStatus, ReportReason, Role, TagCategory
from tests.conftest import sign_in

PUBLIC, MEMBER, OWNER, NOT_OWNER, ADMIN = "public", "member", "owner", "not_owner", "admin"

# Every URL pattern -> who may use it. Placeholders are written without converters.
ACCESS = {
    "/": PUBLIC,
    "/search": PUBLIC,
    "/discover": PUBLIC,
    "/following": MEMBER,
    "/users/<username>": PUBLIC,
    "/authors/<author_id>/follow": NOT_OWNER,
    "/authors/<author_id>/unfollow": NOT_OWNER,
    "/faq": PUBLIC,
    "/login": PUBLIC,
    "/register": PUBLIC,
    "/logout": PUBLIC,
    "/static/<filename>": PUBLIC,
    "/prompts/<prompt_id>": PUBLIC,  # Published prompts only; others are 404 (tested below)
    "/prompts/<prompt_id>/workbench": PUBLIC,
    "/prompts/<prompt_id>/workbench/preview": PUBLIC,
    "/prompts/<prompt_id>/workbench/export/<export_format>": PUBLIC,
    "/prompts/<prompt_id>/workbench/presets": MEMBER,
    "/prompts/<prompt_id>/workbench/presets/<preset_id>": OWNER,
    "/my-prompts": MEMBER,
    "/profile": MEMBER,
    "/profile/password": MEMBER,
    "/prompts/new": MEMBER,
    "/prompts/<prompt_id>/edit": OWNER,
    "/prompts/<prompt_id>/delete": OWNER,
    "/prompts/<prompt_id>/publish": OWNER,
    "/prompts/<prompt_id>/archive": OWNER,
    "/prompts/<prompt_id>/restore": OWNER,
    "/prompts/<prompt_id>/versions/new": OWNER,
    "/prompts/<prompt_id>/versions": OWNER,
    "/prompts/<prompt_id>/versions/compare": OWNER,
    "/prompts/<prompt_id>/versions/<version_number>": OWNER,
    "/prompts/<prompt_id>/versions/<version_number>/rollback": OWNER,
    "/prompts/<prompt_id>/fork": NOT_OWNER,
    "/prompts/<prompt_id>/rate": NOT_OWNER,
    "/prompts/<prompt_id>/reviews": NOT_OWNER,
    "/prompts/<prompt_id>/report": NOT_OWNER,
    "/reviews/<review_id>/edit": OWNER,
    "/reviews/<review_id>/delete": OWNER,
    "/reviews/<review_id>/report": NOT_OWNER,
    "/notifications": MEMBER,
    "/notifications/read-all": MEMBER,
    "/notifications/<notification_id>/read": OWNER,
    "/collections": MEMBER,
    "/collections/<collection_id>": OWNER,
    "/collections/<collection_id>/rename": OWNER,
    "/collections/<collection_id>/delete": OWNER,
    "/collections/prompts/<prompt_id>/add": MEMBER,  # Destination ownership is tested in test_collections.
    "/collections/<collection_id>/prompts/<prompt_id>/remove": OWNER,
    "/admin/reports": ADMIN,
    "/admin/reports/<report_id>/resolve": ADMIN,
    "/admin/tags": ADMIN,
    "/admin/tags/<tag_id>/rename": ADMIN,
    "/admin/tags/<tag_id>/delete": ADMIN,
}


def _pattern(rule):
    """'/prompts/<int(min=1):prompt_id>/edit' -> '/prompts/<prompt_id>/edit'."""
    return re.sub(r"<(?:[^:>]+:)?([^>]+)>", r"<\1>", rule.rule)


def _calls(app, access, ids):
    """(method, url) for every route with this access rule, ids filled in."""
    calls = []
    for rule in app.url_map.iter_rules():
        pattern = _pattern(rule)
        if ACCESS.get(pattern) != access:
            continue
        url = pattern
        for name, value in ids.items():
            url = url.replace(f"<{name}>", str(value))
        for method in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            calls.append((method, url))
    assert calls, f"no routes found for {access}"
    return calls


@pytest.fixture
def world(db, make_user):
    """Alice owns prompts and a collection; Bob is another member."""
    alice = make_user("alice")
    bob = make_user("bob")
    draft = Prompt(owner=alice, status=PromptStatus.DRAFT, title="Alice's draft", description="Private")
    draft.versions.append(PromptVersion(version_number=1, template_body="Explain {{topic}}"))
    published = Prompt(owner=alice, status=PromptStatus.PUBLISHED, title="Alice's prompt", description="Public")
    published.versions.append(PromptVersion(version_number=1, template_body="Summarize {{topic}}"))
    collection = Collection(user=alice, name="Reading list")
    tag = Tag(name="Writing", category=TagCategory.TASK)
    db.session.add_all([draft, published, collection, tag])
    db.session.commit()
    review = Review(user_id=alice.id, prompt_id=published.id, comment="Helpful prompt.")
    report = Report(reporter_id=bob.id, target_prompt_id=published.id, reason=ReportReason.SPAM)
    preset = WorkbenchPreset(user_id=alice.id, prompt_id=draft.id, name="Saved", values_json='{"topic":"x"}')
    notification = Notification(recipient_id=alice.id, actor_id=bob.id, kind=NotificationKind.FOLLOW,
                                message="Bob started following you.")
    db.session.add_all([review, report, preset, notification])
    db.session.commit()
    return {"alice": alice, "bob": bob, "draft": draft, "published": published,
            "ids": {"prompt_id": draft.id, "tag_id": tag.id, "report_id": report.id,
                    "review_id": review.id, "collection_id": collection.id,
                    "author_id": alice.id, "username": alice.username,
                    "version_number": published.versions[0].version_number,
                    "preset_id": preset.id, "notification_id": notification.id,
                    "export_format": "txt", "filename": "css/main.css"}}


# --- (b) role checks on every page and action ---------------------------------
def test_every_route_has_an_access_rule(app):
    """A new route must be added to ACCESS, so the tests below cover it too."""
    patterns = {_pattern(rule) for rule in app.url_map.iter_rules() if not rule.rule.startswith("/_probe")}

    assert patterns - ACCESS.keys() == set(), "add these routes to ACCESS in this file"
    assert ACCESS.keys() - patterns == set(), "these routes no longer exist; remove them from ACCESS"


@pytest.mark.parametrize("access", [MEMBER, OWNER, NOT_OWNER, ADMIN])
def test_signed_out_visitor_gets_401_on_every_protected_action(app, client, world, access):
    for method, url in _calls(app, access, world["ids"]):
        assert client.open(url, method=method).status_code == 401, f"{method} {url}"


def test_owner_gets_403_on_every_not_owner_action(app, client, world):
    """Authors cannot fork, rate, review or report their own prompts."""
    sign_in(client, "alice")
    published_ids = {**world["ids"], "prompt_id": world["published"].id}
    for method, url in _calls(app, NOT_OWNER, published_ids):
        assert client.open(url, method=method).status_code == 403, f"{method} {url}"


def test_member_gets_403_on_every_administrator_action(app, client, world):
    sign_in(client, "bob")
    for method, url in _calls(app, ADMIN, world["ids"]):
        assert client.open(url, method=method).status_code == 403, f"{method} {url}"


@pytest.mark.parametrize("role", [Role.REGISTERED, Role.ADMINISTRATOR])
def test_other_users_get_403_on_every_owner_action(app, client, db, world, role):
    """Only the owner changes a prompt; an administrator is not its owner either."""
    world["bob"].role = role
    db.session.commit()
    sign_in(client, "bob")
    for method, url in _calls(app, OWNER, world["ids"]):
        assert client.open(url, method=method).status_code == 403, f"{method} {url}"
    assert db.session.get(Prompt, world["draft"].id).status == PromptStatus.DRAFT


def test_owner_is_allowed_on_owner_actions(client, world):
    sign_in(client, "alice")
    draft_id = world["draft"].id
    assert client.get(f"/prompts/{draft_id}/edit").status_code == 200
    assert client.get(f"/prompts/{draft_id}/delete").status_code == 200


@pytest.mark.parametrize("method, url", [
    ("GET", "/prompts/{id}"),
    ("GET", "/prompts/{id}/workbench"),
    ("POST", "/prompts/{id}/workbench/preview"),
    ("POST", "/prompts/{id}/workbench/export/txt"),
])
def test_unpublished_prompt_is_not_shown_to_other_users(client, world, method, url):
    url = url.format(id=world["draft"].id)
    assert client.open(url, method=method, json={"topic": "x"}).status_code == 404
    sign_in(client, "bob")
    assert client.open(url, method=method, json={"topic": "x"}).status_code == 404


# --- (a) passwords are stored only as salted hashes -----------------------------
def test_five_accounts_store_no_readable_password_and_each_hash_is_salted(db, make_user):
    for i in range(5):
        make_user(f"member{i}", password="SamePass99")  # one password for all five accounts

    hashes = [user.password_hash for user in db.session.query(User)]
    assert len(hashes) == 5
    assert all("SamePass99" not in value for value in hashes)
    assert all(value.startswith(("scrypt:", "pbkdf2:")) for value in hashes)
    assert len(set(hashes)) == 5  # a different salt per account, so equal passwords look different


# --- (c) text typed by users cannot run as a script -----------------------------
# One script per field, so a test also proves that the field is really on the page.
FIELDS = ("title", "description", "body", "label", "default", "comment", "tag", "display", "details")
MARK = {field: f"<script>alert('{field}')</script>" for field in FIELDS}


def _escaped(field):
    return str(escape(MARK[field]))


@pytest.fixture
def scripted(db, make_user):
    """Every user-typed field the pages show, set to its own script tag."""
    author = make_user("author", display_name=MARK["display"])
    reviewer = make_user("reviewer", display_name=MARK["display"])
    admin = make_user("admin")
    admin.role = Role.ADMINISTRATOR
    tag = Tag(name=MARK["tag"], category=TagCategory.TASK)

    def prompt(status):
        item = Prompt(owner=author, status=status, title=MARK["title"], description=MARK["description"],
                      tags=[tag])  # target_model is picked from a fixed list, not typed
        version = PromptVersion(version_number=1, template_body=f"{MARK['body']} {{{{topic}}}}")
        version.variables.append(PromptVariable(name="topic", label=MARK["label"], default_value=MARK["default"]))
        item.versions.append(version)
        return item

    published, draft = prompt(PromptStatus.PUBLISHED), prompt(PromptStatus.DRAFT)
    db.session.add_all([published, draft])
    db.session.commit()
    review = Review(user_id=reviewer.id, prompt_id=published.id, comment=MARK["comment"])
    db.session.add(review)
    db.session.commit()
    db.session.add_all([
        Report(reporter_id=reviewer.id, target_prompt_id=published.id, reason=ReportReason.OTHER,
               details=MARK["details"]),
        Report(reporter_id=author.id, target_review_id=review.id, reason=ReportReason.SPAM, details=MARK["details"]),
    ])
    db.session.commit()
    return {"published": published, "draft": draft, "tag": tag}


def _assert_plain_text(page, url, fields):
    for field in FIELDS:
        assert MARK[field] not in page, f"{url} shows the {field} as a raw script tag"
    assert "<script>alert" not in page, f"{url} shows a raw script tag"
    for field in fields:
        assert _escaped(field) in page, f"{url} does not show the {field} as text"


def test_script_in_user_fields_is_shown_as_text_on_public_pages(client, scripted):
    pages = {
        "/": ("title", "description", "tag", "display"),
        "/search?q=alert": ("title", "description", "tag", "display"),
        "/users/author": ("title", "description", "tag", "display"),
        f"/prompts/{scripted['published'].id}":
            ("title", "description", "body", "label", "default", "comment", "tag", "display"),
    }
    for url, fields in pages.items():
        _assert_plain_text(client.get(url).get_data(as_text=True), url, fields)


def test_script_in_the_search_box_is_not_reflected_as_html(client):
    page = client.get("/search", query_string={"q": MARK["title"]}).get_data(as_text=True)
    _assert_plain_text(page, "/search?q=<script>", ("title",))


def test_script_in_user_fields_is_shown_as_text_on_owner_pages(client, scripted):
    sign_in(client, "author")
    draft_id = scripted["draft"].id
    pages = {
        "/my-prompts?tab=drafts": ("title", "description"),
        f"/prompts/{draft_id}/edit": ("title", "description", "body", "label", "default", "tag"),
        f"/prompts/{draft_id}/delete": ("title",),
        "/profile": ("display",),
    }
    for url, fields in pages.items():
        _assert_plain_text(client.get(url).get_data(as_text=True), url, fields)


def test_script_in_user_fields_is_shown_as_text_on_administrator_pages(client, scripted):
    sign_in(client, "admin")
    pages = {
        "/admin/reports": ("title", "comment", "details"),
        "/admin/tags": ("tag",),
        f"/admin/tags/{scripted['tag'].id}/delete": ("tag",),
    }
    for url, fields in pages.items():
        _assert_plain_text(client.get(url).get_data(as_text=True), url, fields)


def test_forms_that_show_typed_text_again_after_an_error_escape_it(client, db, scripted):
    """A rejected form puts the typed text back into the page; it must still be plain text."""
    sign_in(client, "author")
    rejected = {
        "/prompts/new": ({"title": "", "description": MARK["description"], "template_body": MARK["body"]},
                         ("description", "body")),
        "/profile": ({"display_name": MARK["display"], "bio": MARK["details"] + "x" * 300}, ("display",)),
    }
    for url, (data, fields) in rejected.items():
        response = client.post(url, data=data)
        assert response.status_code == 400, url
        _assert_plain_text(response.get_data(as_text=True), url, fields)

    client.post("/logout")
    sign_in(client, "admin")
    tag_id = scripted["tag"].id
    for url, data in {"/admin/tags": {"name": MARK["tag"], "category": "Language"},
                      f"/admin/tags/{tag_id}/rename": {"name": MARK["tag"] + "xx"}}.items():  # 31 characters
        response = client.post(url, data=data)
        assert response.status_code == 400, url
        page = response.get_data(as_text=True)
        assert "<script>alert" not in page and str(escape(data["name"])) in page, url


def test_flash_messages_escape_user_text(client, db, make_user):
    admin = make_user("admin")
    admin.role = Role.ADMINISTRATOR
    db.session.commit()
    sign_in(client, "admin")

    response = client.post("/admin/tags", data={"name": "<b>x</b>", "category": TagCategory.TASK},
                           follow_redirects=True)

    page = response.get_data(as_text=True)
    assert "<b>x</b>" not in page and "&lt;b&gt;x&lt;/b&gt;" in page


def test_workbench_output_is_data_not_a_page(client, scripted):
    """The Workbench answers with JSON or a download; neither is opened as HTML."""
    prompt_id = scripted["published"].id
    preview = client.post(f"/prompts/{prompt_id}/workbench/preview", json={"topic": MARK["default"]})
    assert preview.status_code == 200 and preview.mimetype == "application/json"

    for export_format in ("txt", "md", "json"):
        download = client.post(f"/prompts/{prompt_id}/workbench/export/{export_format}",
                               json={"topic": MARK["default"]})
        assert download.status_code == 200, export_format
        assert download.mimetype != "text/html", export_format
        assert download.headers["Content-Disposition"].startswith("attachment"), export_format
        assert download.headers["X-Content-Type-Options"] == "nosniff", export_format
