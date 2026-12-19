"""Access versions through the ordered relationship, including unsaved edits."""

from ..models import PromptVersion
from .base_repository import BaseRepository


class PromptVersionRepository(BaseRepository):
    model = PromptVersion

    @staticmethod
    def history(prompt):
        return list(reversed(prompt.versions))

    @staticmethod
    def by_number(prompt, version_number):
        return next((v for v in prompt.versions if v.version_number == version_number), None)

    @staticmethod
    def append(prompt, version):
        prompt.versions.append(version)
