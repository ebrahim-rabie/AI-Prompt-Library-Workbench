"""Concurrent ratings keep the right count and average."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from app import create_app
from app.config import TestingConfig
from app.extensions import db as _db
from app.models import Prompt, PromptVersion, Rating
from app.models.enums import PromptStatus
from app.services.auth_service import AuthService
from tests.conftest import DEFAULT_PASSWORD, sign_in


def _build_file_backed_app(tmp_path, monkeypatch):
    db_file = tmp_path / "concurrent_ratings.db"
    monkeypatch.setattr(TestingConfig, "SQLALCHEMY_DATABASE_URI", f"sqlite:///{db_file.as_posix()}")
    app = create_app("testing")
    with app.app_context():
        assert _db.engine.url.database == db_file.as_posix()
        _db.create_all()
    return app


def test_twenty_concurrent_ratings_and_updates_keep_exact_count_and_average(tmp_path, monkeypatch):
    app = _build_file_backed_app(tmp_path, monkeypatch)
    try:
        with app.app_context():
            owner = AuthService.register_user(
                username="prompt_owner",
                email="prompt_owner@example.com",
                display_name="Prompt Owner",
                password=DEFAULT_PASSWORD,
                password_confirmation=DEFAULT_PASSWORD,
            )
            prompt = Prompt(
                owner=owner,
                status=PromptStatus.PUBLISHED,
                title="Concurrent rating target",
                description="Prompt for concurrent rating checks",
                target_model="GPT",
            )
            prompt.versions.append(PromptVersion(version_number=1, template_body="Summarize {{topic}}"))
            _db.session.add(prompt)

            raters = []
            for idx in range(1, 21):
                user = AuthService.register_user(
                    username=f"rater_{idx}",
                    email=f"rater_{idx}@example.com",
                    display_name=f"Rater {idx}",
                    password=DEFAULT_PASSWORD,
                    password_confirmation=DEFAULT_PASSWORD,
                )
                raters.append(user.username)
            _db.session.commit()
            prompt_id = prompt.id

        clients = []
        for username in raters:
            client = app.test_client()
            login_resp = sign_in(client, username)
            assert login_resp.status_code == 302
            clients.append(client)

        initial_values = [1, 2, 3, 4, 5] * 3 + [5, 5, 4, 4, 3]  # sum = 66, avg = 3.3
        expected_initial_avg = round(sum(initial_values) / len(initial_values), 1)
        barrier = Barrier(len(clients))

        def submit_rating(pair):
            client, value = pair
            barrier.wait(timeout=10)
            resp = client.post(f"/prompts/{prompt_id}/rate", data={"value": str(value)})
            return resp.status_code, resp.get_data(as_text=True)

        with ThreadPoolExecutor(max_workers=20) as pool:
            results = list(pool.map(submit_rating, zip(clients, initial_values)))

        for status_code, body in results:
            assert status_code == 302
            assert "Traceback" not in body

        with app.app_context():
            _db.session.expire_all()
            saved = _db.session.get(Prompt, prompt_id)
            assert Rating.query.filter_by(prompt_id=prompt_id).count() == 20
            assert saved.rating_count == 20
            assert float(saved.average_rating) == expected_initial_avg

        updated_values = [5, 5, 5, 5, 4] * 4  # sum = 96, avg = 4.8
        expected_updated_avg = round(sum(updated_values) / len(updated_values), 1)
        barrier_update = Barrier(len(clients))

        def update_rating(pair):
            client, value = pair
            barrier_update.wait(timeout=10)
            resp = client.post(f"/prompts/{prompt_id}/rate", data={"value": str(value)})
            return resp.status_code, resp.get_data(as_text=True)

        with ThreadPoolExecutor(max_workers=20) as pool:
            update_results = list(pool.map(update_rating, zip(clients, updated_values)))

        for status_code, body in update_results:
            assert status_code == 302
            assert "Traceback" not in body

        with app.app_context():
            _db.session.expire_all()
            saved = _db.session.get(Prompt, prompt_id)
            assert Rating.query.filter_by(prompt_id=prompt_id).count() == 20
            assert saved.rating_count == 20
            assert float(saved.average_rating) == expected_updated_avg
    finally:
        with app.app_context():
            _db.session.remove()
            _db.engine.dispose()
