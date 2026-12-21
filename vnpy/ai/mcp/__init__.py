"""
MCP frontend of the AI assistant.

The package exposes the same tool registry as the web panel through the
standard Model Context Protocol over stdio.
"""

from .server import AiMcpServer, build_server, main

__all__ = [
    "AiMcpServer",
    "build_server",
    "main",
]
