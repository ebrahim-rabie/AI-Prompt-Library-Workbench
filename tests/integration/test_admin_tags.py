"""Tag management pages for administrators (FR-20, UC-11; Design Figure 15)."""
import pytest

from app.models import Prompt, Tag
from app.models.enums import PromptStatus, Role, TagCategory
from tests.conftest import sign_in


@pytest.fixture
def admin(db, make_user):
    user = make_user("admin")
    user.role = Role.ADMINISTRATOR
    db.session.commit()
    return user


@pytest.mark.parametrize("method, url", [
    ("get", "/admin/tags"),
    ("post", "/admin/tags"),
    ("post", "/admin/tags/1/rename"),
    ("post", "/admin/tags/1/delete"),
])
def test_tag_pages_need_an_administrator(client, make_user, method, url):
    assert getattr(client, method)(url).status_code == 401

    member = make_user("member")
    sign_in(client, member.username)
    assert getattr(client, method)(url).status_code == 403


def test_admin_sees_tags_with_category_and_usage(client, db, admin, make_user):
    owner = make_user("alice")
    used = Tag(name="Translation", category=TagCategory.TASK)
    db.session.add_all([used, Tag(name="Data Cleaning", category=TagCategory.DOMAIN)])
    db.session.add(Prompt(owner_id=owner.id, title="Translate text", status=PromptStatus.PUBLISHED, tags=[used]))
    db.session.commit()
    sign_in(client, admin.username)

    page = client.get("/admin/tags").get_data(as_text=True)

    assert "Translation" in page and "Data Cleaning" in page
    assert 'data-usage="1"' in page and 'data-usage="0"' in page
    assert 'href="/admin/reports"' in page  # the other administration tab


def test_admin_link_is_hidden_from_members(client, make_user):
    member = make_user("member")
    sign_in(client, member.username)

    assert 'href="/admin/tags"' not in client.get("/").get_data(as_text=True)
    assert 'href="/admin/reports"' not in client.get("/").get_data(as_text=True)


def test_admin_adds_a_tag_and_it_appears_in_the_editor(client, db, admin):
    sign_in(client, admin.username)

    response = client.post("/admin/tags", data={"name": "Data Cleaning", "category": TagCategory.DOMAIN})

    assert response.status_code == 302 and response.headers["Location"] == "/admin/tags"
    assert Tag.query.filter_by(name="Data Cleaning", category=TagCategory.DOMAIN).count() == 1
    assert "Data Cleaning" in client.get("/prompts/new").get_data(as_text=True)


def test_duplicate_name_shows_an_error_and_keeps_the_input(client, db, admin):
    db.session.add(Tag(name="Coding", category=TagCategory.TASK))
    db.session.commit()
    sign_in(client, admin.username)

    response = client.post("/admin/tags", data={"name": "coding", "category": TagCategory.TASK})

    page = response.get_data(as_text=True)
    assert response.status_code == 400
    assert "A tag with this name already exists." in page
    assert 'value="coding"' in page
    assert Tag.query.count() == 1


def test_admin_renames_a_tag(client, db, admin):
    tag = Tag(name="Codeing", category=TagCategory.TASK)
    db.session.add(tag)
    db.session.commit()
    sign_in(client, admin.username)

    response = client.post(f"/admin/tags/{tag.id}/rename", data={"name": "Coding"})

    assert response.status_code == 302
    assert db.session.get(Tag, tag.id).name == "Coding"


def test_invalid_rename_shows_the_error(client, db, admin):
    tag = Tag(name="Coding", category=TagCategory.TASK)
    db.session.add(tag)
    db.session.commit()
    sign_in(client, admin.username)

    response = client.post(f"/admin/tags/{tag.id}/rename", data={"name": "x"})

    assert response.status_code == 400
    assert "Use 2 to 30 characters." in response.get_data(as_text=True)
    assert db.session.get(Tag, tag.id).name == "Coding"


def test_admin_deletes_an_unused_tag_but_not_a_used_one(client, db, admin, make_user):
    owner = make_user("alice")
    used = Tag(name="Used", category=TagCategory.TASK)
    unused = Tag(name="Unused", category=TagCategory.TASK)
    db.session.add_all([used, unused])
    db.session.add(Prompt(owner_id=owner.id, title="Uses a tag", tags=[used]))
    db.session.commit()
    used_id, unused_id = used.id, unused.id
    sign_in(client, admin.username)

    confirmation = client.get(f"/admin/tags/{unused_id}/delete").get_data(as_text=True)
    assert "Unused" in confirmation and 'name="confirm" value="yes"' in confirmation
    # Without the confirmation the tag stays.
    assert client.post(f"/admin/tags/{unused_id}/delete").status_code == 302
    assert db.session.get(Tag, unused_id) is not None

    assert client.post(f"/admin/tags/{unused_id}/delete", data={"confirm": "yes"}).status_code == 302
    assert db.session.get(Tag, unused_id) is None

    response = client.post(f"/admin/tags/{used_id}/delete", data={"confirm": "yes"}, follow_redirects=True)
    assert "Tag in use, rename it instead." in response.get_data(as_text=True)
    assert db.session.get(Tag, used_id) is not None


def test_unknown_tag_gives_404(client, admin):
    sign_in(client, admin.username)

    assert client.post("/admin/tags/999/rename", data={"name": "Valid"}).status_code == 404
    assert client.post("/admin/tags/999/delete", data={"confirm": "yes"}).status_code == 404
    assert client.get("/admin/tags/999/delete").status_code == 404
