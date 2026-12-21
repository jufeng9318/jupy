"""
AI assistant of the trading platform.

The package provides a controlled tool layer, a data profiling layer, an
agent loop built on the OpenAI compatible protocol and an audit trail of
every generated artifact.

The module never touches the desktop user interface and never places an
order, so it can run on a headless server.
"""

from .errors import AiError, ModelError, ToolError

__all__ = [
    "AiError",
    "ModelError",
    "ToolError",
]
