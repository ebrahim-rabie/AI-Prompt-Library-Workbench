"""Persistence for the administrator decision shared by related reports."""

from ..models import ModerationAction
from .base_repository import BaseRepository


class ModerationActionRepository(BaseRepository):
    model = ModerationAction
