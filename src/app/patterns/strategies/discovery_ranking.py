"""Strategy pattern for Trending & Recommended prompt ranking (Bonus 1D + FR-23)."""

from abc import ABC, abstractmethod

from ...utils import utcnow


class DiscoveryRankingStrategy(ABC):
    """Strategy interface for ranking published prompts on the Discover page."""

    key: str = ""
    label: str = ""

    @abstractmethod
    def rank(self, prompts, *, rating_counts, user=None, user_signals=None, limit=12, now=None):
        """Return ``(ranked_prompts, is_personalized)``."""


class TrendingRankingStrategy(DiscoveryRankingStrategy):
    """Recency-weighted popularity ranking combining forks, ratings, and age decay."""

    key = "trending"
    label = "Trending"

    def rank(self, prompts, *, rating_counts, user=None, user_signals=None, limit=12, now=None):
        reference = now or utcnow()

        def score(prompt):
            age_seconds = max(0.0, (reference - prompt.created_at).total_seconds()) if prompt.created_at else 0.0
            age_days = age_seconds / 86_400.0
            engagement = (
                (prompt.fork_count or 0) * 3.0
                + float(prompt.average_rating or 0) * 2.0
                + rating_counts.get(prompt.id, 0) * 1.5
            )
            decayed = engagement / ((age_days + 2.0) ** 0.7)
            return (decayed, prompt.created_at, prompt.id)

        ranked = sorted(prompts, key=score, reverse=True)
        return ranked[:limit], False


class RecommendedRankingStrategy(DiscoveryRankingStrategy):
    """Personalized tag/model affinity ranking with graceful Trending fallback."""

    key = "recommended"
    label = "Recommended for you"

    def __init__(self, fallback_strategy=None):
        self._fallback = fallback_strategy or TrendingRankingStrategy()

    def rank(self, prompts, *, rating_counts, user=None, user_signals=None, limit=12, now=None):
        signals = user_signals or {}
        preferred_tags = set(signals.get("preferred_tag_ids") or ())
        preferred_models = set(signals.get("preferred_models") or ())
        excluded_ids = set(signals.get("excluded_prompt_ids") or ())

        if user is None or (not preferred_tags and not preferred_models):
            return self._fallback.rank(
                prompts,
                rating_counts=rating_counts,
                user=user,
                user_signals=user_signals,
                limit=limit,
                now=now,
            )

        candidates = [
            prompt for prompt in prompts
            if prompt.owner_id != user.id and prompt.id not in excluded_ids
        ]
        if not candidates:
            return [], True

        def score(prompt):
            prompt_tag_ids = {tag.id for tag in prompt.tags}
            tag_overlap = len(prompt_tag_ids & preferred_tags)
            model_bonus = 2.5 if prompt.target_model in preferred_models else 0.0
            quality = float(prompt.average_rating or 0) + (prompt.fork_count or 0) * 0.25
            affinity = tag_overlap * 4.0 + model_bonus + quality
            return (affinity, float(prompt.average_rating or 0), prompt.created_at, prompt.id)

        ranked = sorted(candidates, key=score, reverse=True)
        return ranked[:limit], True


class DiscoveryRankingRegistry:
    """Registry mapping discovery mode keys to DiscoveryRankingStrategy instances."""

    def __init__(self, strategies, default_key="trending"):
        self._strategies = {}
        self._default_key = default_key
        for strategy in strategies:
            self.register(strategy)
        if self._default_key not in self._strategies:
            raise ValueError(f"Default discovery strategy '{default_key}' is not registered.")

    def register(self, strategy):
        if not isinstance(strategy, DiscoveryRankingStrategy) or not strategy.key:
            raise TypeError("Strategy must be a DiscoveryRankingStrategy with a non-empty key.")
        self._strategies[strategy.key] = strategy

    def normalize(self, key):
        cleaned = (key or "").strip().lower()
        return cleaned if cleaned in self._strategies else self._default_key

    def get(self, key):
        return self._strategies[self.normalize(key)]

    def options(self):
        return tuple((strategy.key, strategy.label) for strategy in self._strategies.values())


DEFAULT_DISCOVERY_REGISTRY = DiscoveryRankingRegistry(
    [
        TrendingRankingStrategy(),
        RecommendedRankingStrategy(),
    ],
    default_key="trending",
)
