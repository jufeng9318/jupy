"""
Web interface module for the VeighNa trading platform.

Provides a FastAPI based backend that exposes the core trading and
research capabilities over HTTP and WebSocket, so that the platform can
be operated from a browser on a headless server.
"""

from .core.app import create_app


__all__ = [
    "create_app",
]
