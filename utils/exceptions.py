
class TicketManagementError(Exception):
    """Base exception for the ticket management system."""


class InvalidInputError(TicketManagementError, ValueError):
    """Raised when an input value is invalid."""


class InvalidObjectTypeError(TicketManagementError, TypeError):
    """Raised when an object has an unexpected type."""


class TicketNotFoundError(TicketManagementError):
    """Raised when a requested ticket does not exist."""


class DuplicateTicketError(TicketManagementError):
    """Raised when a ticket ID already exists."""


class InvalidTicketOperationError(TicketManagementError):
    """Raised when a ticket operation is not allowed."""


class DuplicateUserError(TicketManagementError):
    """Raised when a user ID or email already exists."""


class UserNotFoundError(TicketManagementError):
    """Raised when a requested user does not exist."""


class AuthenticationError(TicketManagementError):
    """Raised when user authentication fails."""


class InvalidAccessTokenError(AuthenticationError):
    """Raised when an access token is invalid or expired."""


class LLMError(TicketManagementError):
    """Base exception for language model operations."""


class LLMConfigurationError(LLMError):
    """Raised when the LLM client is not configured correctly."""


class LLMRequestError(LLMError):
    """Raised when the model provider rejects or fails a request."""
