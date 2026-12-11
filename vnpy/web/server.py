"""
Entry point of the web service.

Run with::

    uvicorn vnpy.web.server:app --host 0.0.0.0 --port 8000 --workers 1
"""

import os
from pathlib import Path


def prepare_runtime_dir() -> None:
    """
    Make the runtime directory deterministic before the engine starts.

    The main engine changes the working directory to the trader runtime
    directory, and the runtime directory of the trading platform is
    resolved when ``vnpy.trader.utility`` is imported. Both have to be
    prepared before any other module of the package is loaded.
    """
    from .core.config import get_config

    config = get_config()
    config.data_root.mkdir(parents=True, exist_ok=True)

    trader_dir: str = os.environ.get("VNPY_TRADER_DIR", "")
    if trader_dir:
        Path(trader_dir).mkdir(parents=True, exist_ok=True)


prepare_runtime_dir()

from .core.app import create_app   # noqa: E402


app = create_app()
