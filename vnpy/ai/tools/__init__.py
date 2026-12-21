"""
Tool layer of the AI assistant.

The registry is the single source of truth shared by the web panel and
by the MCP server.
"""

from .registry import (
    Access,
    Danger,
    ToolContext,
    ToolRegistry,
    ToolSpec,
    build_parameters_schema,
    get_registry,
    reset_registry,
)

__all__ = [
    "Access",
    "Danger",
    "ToolContext",
    "ToolRegistry",
    "ToolSpec",
    "build_parameters_schema",
    "get_registry",
    "reset_registry",
]
