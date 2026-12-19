"""Model layer: ORM entities (Design 4.1.2, Figure 16).

Importing this package registers all 13 tables plus the 2 link tables.
"""
from .collection import FAVORITES_NAME, Collection, collection_prompts
from .feedback import Rating, Review
from .follow import Follow
from .moderation import ModerationAction, Report
from .notification import Notification
from .prompt import Prompt, PromptVariable, PromptVersion
from .tag import Tag, prompt_tags
from .user import User
from .workbench_preset import WorkbenchPreset

__all__ = [
    "User",
    "Follow",
    "Prompt",
    "PromptVersion",
    "PromptVariable",
    "Tag",
    "prompt_tags",
    "Collection",
    "collection_prompts",
    "FAVORITES_NAME",
    "Rating",
    "Review",
    "Report",
    "ModerationAction",
    "Notification",
    "WorkbenchPreset",
]
