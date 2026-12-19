"""Seed 1,000 realistic published prompts for NFR-01 performance testing.

Usage (from repository root):
    python deployment/seed_perf.py
    python deployment/seed_perf.py --db instance/perf.db --count 1000
"""
import argparse
from datetime import datetime, timedelta
import os
from pathlib import Path
import random
import sys

from werkzeug.security import generate_password_hash

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "src"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

TOPICS = (
    "code review",
    "unit testing",
    "article summary",
    "SQL optimization",
    "marketing copy",
    "study guide",
    "bug triage",
    "API documentation",
    "data cleaning",
    "translation workflow",
    "meeting notes",
    "product roadmap",
    "email drafting",
    "research synthesis",
    "interview prep",
)

TONES = ("concise", "analytical", "friendly", "technical", "executive")


def seed_performance_dataset(count=1000, user_count=25, seed=2026):
    """Populate the active Flask app database up to ``count`` published prompts."""
    from app.models import Collection, FAVORITES_NAME, Prompt, PromptVariable, PromptVersion, Rating, Review, User
    from app.models.enums import AccountStatus, PromptStatus, ReviewStatus, Role, TargetModel, VarType
    from app.repositories.prompt_repository import PromptRepository
    from app.repositories.rating_repository import RatingRepository
    from app.repositories.review_repository import ReviewRepository
    from app.repositories.tag_repository import TagRepository
    from app.repositories.transaction import transaction
    from app.repositories.user_repository import UserRepository
    from deployment.seed import seed_tags

    rng = random.Random(seed)
    seed_tags()
    tags = TagRepository.by_id_order()

    # Reuse one salted hash for synthetic load-test users so seeding stays fast.
    password_hash = generate_password_hash("PerfPass123!")
    authors = []
    with transaction():
        for idx in range(1, user_count + 1):
            username = f"perf_author_{idx:02d}"
            user = UserRepository.find_by_username_or_email(username)
            if user is None:
                user = User(
                    username=username,
                    email=f"{username}@example.com",
                    password_hash=password_hash,
                    display_name=f"Perf Author {idx:02d}",
                    role=Role.REGISTERED,
                    status=AccountStatus.ACTIVE,
                )
                user.collections.append(Collection(name=FAVORITES_NAME, is_default=True))
                UserRepository.add(user)
            authors.append(user)

    existing_published = PromptRepository.published_count()
    to_create = max(0, count - existing_published)
    if to_create == 0:
        return existing_published

    base_time = datetime(2026, 1, 1, 9, 0, 0)
    batch_size = 100

    def add_prompt(offset):
        number = existing_published + offset + 1
        author = authors[offset % len(authors)]
        topic = TOPICS[offset % len(TOPICS)]
        tone = TONES[(offset // len(TOPICS)) % len(TONES)]
        target_model = TargetModel.ALL[offset % len(TargetModel.ALL)]
        chosen_tags = rng.sample(tags, k=rng.randint(1, min(3, len(tags))))
        avg_rating = round(rng.uniform(2.0, 5.0), 1)
        fork_count = rng.randint(0, 40)

        prompt = Prompt(
            owner_id=author.id,
            title=f"{topic.title()} template #{number:04d}",
            description=f"Reusable {tone} prompt template for {topic} tasks with structured variables.",
            target_model=target_model,
            status=PromptStatus.PUBLISHED,
            average_rating=avg_rating,
            fork_count=fork_count,
            created_at=base_time + timedelta(minutes=number * 5),
            tags=chosen_tags,
        )
        version = PromptVersion(
            version_number=1,
            template_body=(
                f"You are an expert assistant for {topic}.\n"
                "Subject: {{subject}}\n"
                "Context: {{context}}\n"
                "Limit response to {{max_words}} words in a {{tone}} style."
            ),
        )
        version.variables.extend([
            PromptVariable(
                name="subject",
                label="Subject",
                data_type=VarType.TEXT,
                default_value=topic,
                is_required=True,
            ),
            PromptVariable(
                name="context",
                label="Context",
                data_type=VarType.LONG_TEXT,
                default_value="Provide key constraints and target audience.",
                is_required=False,
            ),
            PromptVariable(
                name="max_words",
                label="Max words",
                data_type=VarType.NUMBER,
                default_value="200",
                is_required=True,
            ),
            PromptVariable(
                name="tone",
                label="Tone",
                data_type=VarType.TEXT,
                default_value=tone,
                is_required=False,
            ),
        ])
        prompt.versions.append(version)
        PromptRepository.add(prompt)

        # Add ratings and a review on every 5th prompt so details & cards exercise real joins.
        if offset % 5 == 0 and len(authors) >= 3:
            rater = authors[(offset + 1) % len(authors)]
            score = max(1, min(5, int(round(avg_rating))))
            RatingRepository.add(Rating(user_id=rater.id, prompt=prompt, value=score))
            ReviewRepository.add(
                Review(
                    user_id=rater.id,
                    prompt=prompt,
                    comment=f"Clear structure and helpful defaults for {topic}.",
                    status=ReviewStatus.VISIBLE,
                )
            )

    for start in range(0, to_create, batch_size):
        with transaction():
            for offset in range(start, min(start + batch_size, to_create)):
                add_prompt(offset)

    return PromptRepository.published_count()


def main():
    parser = argparse.ArgumentParser(description="Seed 1,000 published prompts for NFR-01 testing.")
    parser.add_argument("--db", default="instance/perf.db", help="SQLite DB path (ignored if DATABASE_URL is set).")
    parser.add_argument("--count", type=int, default=1000, help="Target number of published prompts (default: 1000).")
    args = parser.parse_args()

    # The target database is a setting of this app only; the process environment is not changed.
    overrides = None
    if not os.environ.get("DATABASE_URL"):
        db_path = (ROOT / args.db).resolve()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        overrides = {"SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path.as_posix()}"}

    from app import create_app
    from app.extensions import db

    app = create_app("development", overrides=overrides)
    with app.app_context():
        db.create_all()
        total = seed_performance_dataset(count=args.count)
        print(f"Performance dataset ready: {total} published prompts in {app.config['SQLALCHEMY_DATABASE_URI']}")


if __name__ == "__main__":
    main()
