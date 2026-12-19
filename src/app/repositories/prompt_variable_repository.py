"""Variable storage for a single version."""

from ..models import PromptVariable
from .base_repository import BaseRepository


class PromptVariableRepository(BaseRepository):
    model = PromptVariable

    @staticmethod
    def by_name(version):
        return {variable.name: variable for variable in version.variables}

    @staticmethod
    def replace(version, variables):
        # Removing a variable from this relationship also removes its stored row.
        version.variables = variables
