"""Exceptions raised by services and handled by controllers."""

from ..repositories.transaction import PersistenceError as PersistenceError


class ValidationError(Exception):
    """One or more input fields are invalid. `errors` maps field name -> message."""

    def __init__(self, errors):
        super().__init__("Invalid input")
        self.errors = dict(errors)


class AuthenticationError(Exception):
    """Sign-in refused. `message` is safe to show to the user."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


class PromptNotAvailable(Exception):
    """The prompt exists but this viewer may not see it (archived, hidden or a draft of someone else)."""


class AuthorNotAvailable(Exception):
    """The author does not exist or their account is suspended."""


class NotificationNotFound(Exception):
    """No notification has this id (FR-25)."""


class ForbiddenActionError(Exception):
    """Action is forbidden for this user."""

    def __init__(self, message="You are not allowed to perform this action."):
        super().__init__(message)
        self.message = message


class AlreadyReportedError(ValidationError):
    """Item was already reported by this user."""

    def __init__(self, message="You have already reported this item."):
        super().__init__({"report": message})
        self.message = message
