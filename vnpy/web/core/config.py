"""
Configuration of the web service.
"""

import os
from pathlib import Path
from functools import lru_cache

from pydantic import BaseModel


def _env_bool(name: str, default: bool = False) -> bool:
    """
    Read a boolean flag from the environment.
    """
    value: str = os.environ.get(name, "")
    if not value:
        return default

    return value.strip().lower() in {"1", "true", "yes", "on"}


class WebConfig(BaseModel):
    """
    Runtime configuration of the web service.
    """

    data_root: Path = Path("./web_data")
    token_secret: str = "vnpy-web-default-secret"
    token_ttl: int = 24 * 3600
    trading_enabled: bool = False
    max_concurrent_backtests: int = 2
    backtest_timeout: int = 2 * 3600
    tick_interval: float = 0.1
    log_interval: float = 0.2
    log_batch_size: int = 20
    queue_maxsize: int = 1000
    heartbeat_interval: float = 20.0

    def user_root(self, user_id: str) -> Path:
        """
        Return the root directory of a specific user.
        """
        return self.data_root.joinpath("users", user_id)

    def user_strategy_manager_path(self, user_id: str) -> Path:
        """
        Return the strategy manager directory of a specific user.
        """
        return self.user_root(user_id).joinpath("strategy_manager")

    def user_lab_path(self, user_id: str, lab_name: str = "default") -> Path:
        """
        Return the alpha lab directory of a specific user.
        """
        return self.user_root(user_id).joinpath("lab", lab_name)

    def shared_lab_path(self) -> Path:
        """
        Return the shared alpha lab directory.
        """
        return self.data_root.joinpath("shared", "lab")


@lru_cache(maxsize=1)
def get_config() -> WebConfig:
    """
    Build the configuration from the environment.
    """
    data_root: str = os.environ.get("VNPY_WEB_ROOT", "")
    if not data_root:
        data_root = str(Path.home().joinpath(".vntrader", "web"))

    token_secret: str = os.environ.get("VNPY_WEB_TOKEN_SECRET", "")
    if not token_secret:
        token_secret = "vnpy-web-default-secret"

    return WebConfig(
        data_root=Path(data_root),
        token_secret=token_secret,
        token_ttl=int(os.environ.get("VNPY_WEB_TOKEN_TTL", 24 * 3600)),
        trading_enabled=_env_bool("VNPY_WEB_TRADING_ENABLED", False),
        max_concurrent_backtests=int(os.environ.get("VNPY_WEB_MAX_BACKTESTS", 2)),
        backtest_timeout=int(os.environ.get("VNPY_WEB_BACKTEST_TIMEOUT", 2 * 3600)),
    )
