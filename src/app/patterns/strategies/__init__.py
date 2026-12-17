"""Strategy pattern implementations for prompt sorting and Workbench exports (Bonus 1D)."""

from .discovery_ranking import (
    DEFAULT_DISCOVERY_REGISTRY,
    DiscoveryRankingRegistry,
    DiscoveryRankingStrategy,
    RecommendedRankingStrategy,
    TrendingRankingStrategy,
)
from .prompt_sorting import (
    DEFAULT_SORT_REGISTRY,
    HighestRatedSortStrategy,
    MostForkedSortStrategy,
    NewestSortStrategy,
    PromptSortStrategy,
    SortStrategyRegistry,
)
from .workbench_export import (
    DEFAULT_EXPORT_REGISTRY,
    ExportFormatStrategy,
    ExportStrategyRegistry,
    JsonExportStrategy,
    MarkdownExportStrategy,
    PlainTextExportStrategy,
)

__all__ = [
    "DiscoveryRankingStrategy",
    "TrendingRankingStrategy",
    "RecommendedRankingStrategy",
    "DiscoveryRankingRegistry",
    "DEFAULT_DISCOVERY_REGISTRY",
    "PromptSortStrategy",
    "NewestSortStrategy",
    "HighestRatedSortStrategy",
    "MostForkedSortStrategy",
    "SortStrategyRegistry",
    "DEFAULT_SORT_REGISTRY",
    "ExportFormatStrategy",
    "PlainTextExportStrategy",
    "MarkdownExportStrategy",
    "JsonExportStrategy",
    "ExportStrategyRegistry",
    "DEFAULT_EXPORT_REGISTRY",
]
