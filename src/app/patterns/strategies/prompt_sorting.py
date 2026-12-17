"""Strategy pattern for sorting published prompt search results (Bonus 1D, FR-10)."""

from abc import ABC, abstractmethod

from ...models import Prompt


class PromptSortStrategy(ABC):
    """Strategy interface for ordering a SQLAlchemy Prompt query."""

    key: str = ""
    label: str = ""

    @abstractmethod
    def apply(self, query):
        """Return ``query`` with this strategy's ORDER BY clause applied."""


class NewestSortStrategy(PromptSortStrategy):
    key = "newest"
    label = "Newest"

    def apply(self, query):
        return query.order_by(Prompt.created_at.desc(), Prompt.id.desc())


class HighestRatedSortStrategy(PromptSortStrategy):
    key = "highest_rated"
    label = "Highest rated"

    def apply(self, query):
        return query.order_by(Prompt.average_rating.desc(), Prompt.created_at.desc(), Prompt.id.desc())


class MostForkedSortStrategy(PromptSortStrategy):
    key = "most_forked"
    label = "Most forked"

    def apply(self, query):
        return query.order_by(Prompt.fork_count.desc(), Prompt.created_at.desc(), Prompt.id.desc())


class SortStrategyRegistry:
    """Registry mapping sort keys to PromptSortStrategy instances (Open/Closed Principle)."""

    def __init__(self, strategies, default_key="newest"):
        self._strategies = {}
        self._default_key = default_key
        for strategy in strategies:
            self.register(strategy)
        if self._default_key not in self._strategies:
            raise ValueError(f"Default sort strategy '{default_key}' is not registered.")

    def register(self, strategy):
        if not isinstance(strategy, PromptSortStrategy) or not strategy.key:
            raise TypeError("Strategy must be a PromptSortStrategy with a non-empty key.")
        self._strategies[strategy.key] = strategy

    def normalize(self, key):
        cleaned = (key or "").strip()
        return cleaned if cleaned in self._strategies else self._default_key

    def get(self, key):
        return self._strategies[self.normalize(key)]

    def options(self):
        return tuple((strategy.key, strategy.label) for strategy in self._strategies.values())

    def keys(self):
        return set(self._strategies.keys())


DEFAULT_SORT_REGISTRY = SortStrategyRegistry(
    [
        NewestSortStrategy(),
        HighestRatedSortStrategy(),
        MostForkedSortStrategy(),
    ],
    default_key="newest",
)
