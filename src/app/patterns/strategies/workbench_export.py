"""Strategy pattern for Workbench export serialization formats (Bonus 1D, FR-13)."""

from abc import ABC, abstractmethod
import json


class ExportFormatStrategy(ABC):
    """Strategy interface for turning a rendered Workbench result into file bytes."""

    format_name: str = ""
    extension: str = ""
    mimetype: str = "application/octet-stream"

    @abstractmethod
    def serialize(self, *, prompt_title, version_number, values, generated_text):
        """Return UTF-8 encoded bytes for this export format."""


class PlainTextExportStrategy(ExportFormatStrategy):
    format_name = "txt"
    extension = "txt"
    mimetype = "text/plain"

    def serialize(self, *, prompt_title, version_number, values, generated_text):
        return generated_text.encode("utf-8")


class MarkdownExportStrategy(ExportFormatStrategy):
    format_name = "md"
    extension = "md"
    mimetype = "text/markdown"

    def serialize(self, *, prompt_title, version_number, values, generated_text):
        return generated_text.encode("utf-8")


class JsonExportStrategy(ExportFormatStrategy):
    format_name = "json"
    extension = "json"
    mimetype = "application/json; charset=utf-8"

    def serialize(self, *, prompt_title, version_number, values, generated_text):
        payload = {
            "title": prompt_title,
            "version_number": version_number,
            "values": values,
            "generated_text": generated_text,
        }
        return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


class ExportStrategyRegistry:
    """Registry mapping format names to ExportFormatStrategy implementations."""

    def __init__(self, strategies):
        self._strategies = {}
        for strategy in strategies:
            self.register(strategy)

    def register(self, strategy):
        if not isinstance(strategy, ExportFormatStrategy) or not strategy.format_name:
            raise TypeError("Strategy must be an ExportFormatStrategy with a non-empty format_name.")
        self._strategies[strategy.format_name] = strategy

    def get(self, format_name):
        if format_name not in self._strategies:
            raise KeyError(f"Unsupported export format: {format_name}")
        return self._strategies[format_name]

    def supported_formats(self):
        return tuple(self._strategies.keys())


DEFAULT_EXPORT_REGISTRY = ExportStrategyRegistry([
    PlainTextExportStrategy(),
    MarkdownExportStrategy(),
    JsonExportStrategy(),
])
