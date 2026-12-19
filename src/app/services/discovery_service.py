"""DiscoveryService - Trending & Recommended prompt discovery (Bonus FR-23)."""

from ..patterns.strategies import DEFAULT_DISCOVERY_REGISTRY
from ..repositories.collection_repository import CollectionRepository
from ..repositories.prompt_repository import PromptRepository
from ..repositories.rating_repository import RatingRepository
from .search_service import SearchService


class DiscoveryService:
    DEFAULT_LIMIT = 12

    @staticmethod
    def _collect_user_signals(user):
        """Derive preferred tags, models, and already-saved prompt IDs from user activity."""
        if user is None:
            return None

        saved_ids = CollectionRepository.saved_prompt_ids(user.id)
        highly_rated_ids = RatingRepository.prompt_ids_at_least(user.id, 4)
        forked_origin_ids = PromptRepository.forked_origin_ids(user.id)

        affinity_ids = saved_ids | highly_rated_ids | forked_origin_ids
        preferred_tag_ids = set()
        preferred_models = set()
        if affinity_ids:
            for item in PromptRepository.with_tags(affinity_ids):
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
        prompts = PromptRepository.all_public()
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
