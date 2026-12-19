"""DiscoveryService - Trending & Recommended prompt discovery (Bonus FR-23)."""

from sqlalchemy.orm import contains_eager, selectinload

from ..extensions import db
from ..models import Collection, Prompt, Rating, User, collection_prompts
from ..models.enums import AccountStatus, PromptStatus
from ..patterns.strategies import DEFAULT_DISCOVERY_REGISTRY
from .search_service import SearchService


class DiscoveryService:
    DEFAULT_LIMIT = 12

    @staticmethod
    def _collect_user_signals(user):
        """Derive preferred tags, models, and already-saved prompt IDs from user activity."""
        if user is None:
            return None

        saved_ids = set(
            db.session.scalars(
                db.select(collection_prompts.c.prompt_id)
                .join(Collection, Collection.id == collection_prompts.c.collection_id)
                .where(Collection.user_id == user.id)
            ).all()
        )
        highly_rated_ids = set(
            db.session.scalars(
                db.select(Rating.prompt_id).where(Rating.user_id == user.id, Rating.value >= 4)
            ).all()
        )
        forked_origin_ids = set(
            db.session.scalars(
                db.select(Prompt.original_prompt_id).where(
                    Prompt.owner_id == user.id,
                    Prompt.original_prompt_id.is_not(None),
                )
            ).all()
        )

        affinity_ids = saved_ids | highly_rated_ids | forked_origin_ids
        preferred_tag_ids = set()
        preferred_models = set()
        if affinity_ids:
            affinity_prompts = db.session.scalars(
                db.select(Prompt)
                .where(Prompt.id.in_(affinity_ids))
                .options(selectinload(Prompt.tags))
            ).all()
            for item in affinity_prompts:
                if item.target_model:
                    preferred_models.add(item.target_model)
                for tag in item.tags:
                    preferred_tag_ids.add(tag.id)

        return {
            "preferred_tag_ids": preferred_tag_ids,
            "preferred_models": preferred_models,
            "excluded_prompt_ids": saved_ids,
        }

    @staticmethod
    def discover(
        mode="trending",
        user=None,
        limit=DEFAULT_LIMIT,
        *,
        registry=DEFAULT_DISCOVERY_REGISTRY,
        now=None,
    ):
        """Rank published prompts from active authors using the selected DiscoveryRankingStrategy."""
        strategy = registry.get(mode)
        prompts = (
            Prompt.query
            .join(Prompt.owner)
            .filter(
                Prompt.status == PromptStatus.PUBLISHED,
                User.status == AccountStatus.ACTIVE,
            )
            .options(contains_eager(Prompt.owner), selectinload(Prompt.tags))
            .all()
        )
        rating_counts = SearchService.rating_counts_for(prompts)
        signals = DiscoveryService._collect_user_signals(user) if strategy.key == "recommended" else None
        ranked, is_personalized = strategy.rank(
            prompts,
            rating_counts=rating_counts,
            user=user,
            user_signals=signals,
            limit=limit,
            now=now,
        )
        return {
            "mode": strategy.key,
            "label": strategy.label,
            "prompts": ranked,
            "rating_counts": rating_counts,
            "is_personalized": is_personalized,
            "modes": registry.options(),
        }
