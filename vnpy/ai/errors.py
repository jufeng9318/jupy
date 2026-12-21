"""
Errors raised by the AI tool layer.

The traceback of an exception never reaches the model, because a stack
trace is neither actionable nor safe to render. The tools raise a
``ToolError`` instead, which carries a short Chinese message and an
optional structured detail.
"""

from typing import Any


class AiError(Exception):
    """
    Base error of the AI assistant.
    """


class ToolError(AiError):
    """
    Raised when a tool fails.

    The message is meant to be shown to the model and to the user, while
    the detail holds machine readable context such as the violated rules
    of the AST guard.
    """

    def __init__(
        self,
        code: str,
        message: str,
        detail: dict[str, Any] | None = None
    ) -> None:
        """
        Constructor.
        """
        super().__init__(message)

        self.code: str = code
        self.message: str = message
        self.detail: dict[str, Any] = detail or {}

    def to_dict(self) -> dict[str, Any]:
        """
        Return the json serializable form of the error.
        """
        return {
            "code": self.code,
            "message": self.message,
            "detail": self.detail,
        }


class ModelError(AiError):
    """
    Raised when the model service is unreachable or returns an error.
    """

    def __init__(
        self,
        code: str,
        message: str,
        retryable: bool = False
    ) -> None:
        """
        Constructor.
        """
        super().__init__(message)

        self.code: str = code
        self.message: str = message
        self.retryable: bool = retryable

    def to_dict(self) -> dict[str, Any]:
        """
        Return the json serializable form of the error.
        """
        return {
            "code": self.code,
            "message": self.message,
            "retryable": self.retryable,
        }
