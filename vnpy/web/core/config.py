"""
Configuration of the web service.
"""

import logging
import os
import secrets
from pathlib import Path
from functools import lru_cache

from pydantic import BaseModel


logger = logging.getLogger(__name__)

# Placeholder secrets are treated as unset, so a deployment can never
# sign its session tokens with a public known value
DEFAULT_SECRET_PLACEHOLDERS: set[str] = {
    "",
    "vnpy-web-default-secret",
    "change-me-in-production",
}


def _env_bool(name: str, default: bool = False) -> bool:
    """
    Read a boolean flag from the environment.
    """
    value: str = os.environ.get(name, "")
    if not value:
        return default

    return value.strip().lower() in {"1", "true", "yes", "on"}


def resolve_token_secret() -> str:
    """
    Resolve the token secret from the environment.

    When the environment does not provide a custom secret, a random per
    process secret is generated, so the tokens can never be forged with
    a hard coded default value. The price is that the sessions expire on
    every restart, which is why production deployments must configure
    VNPY_WEB_TOKEN_SECRET explicitly.
    """
    value: str = os.environ.get("VNPY_WEB_TOKEN_SECRET", "").strip()

    if value not in DEFAULT_SECRET_PLACEHOLDERS:
        return value

    logger.warning(
        "未设置有效的 VNPY_WEB_TOKEN_SECRET，本次启动将使用随机密钥，"
        "服务重启后需要重新登录；生产环境请显式配置该环境变量"
    )
    return secrets.token_urlsafe(32)


class WebConfig(BaseModel):
    """
    Runtime configuration of the web service.
    """

    data_root: Path = Path("./web_data")
    token_secret: str = "vnpy-web-default-secret"
    token_ttl: int = 24 * 3600
    trading_enabled: bool = False
    live_confirm_ttl: float = 120.0
    gateway_monitor_interval: float = 5.0
    gateway_reconnect_delay: float = 2.0
    gateway_reconnect_max_delay: float = 60.0
    gateway_connect_grace: float = 15.0
    strategy_run_monitor_interval: float = 10.0
    run_stale_tick_seconds: float = 300.0
    run_order_stale_seconds: float = 300.0
    run_reject_window_seconds: float = 300.0
    run_reject_threshold: int = 5
    run_loss_warn_ratio: float = 0.8
    max_concurrent_backtests: int = 2
    max_queued_backtests: int = 20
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

    max_concurrent: int = int(os.environ.get("VNPY_WEB_MAX_BACKTESTS", 2))

    return WebConfig(
        data_root=Path(data_root),
        token_secret=resolve_token_secret(),
        token_ttl=int(os.environ.get("VNPY_WEB_TOKEN_TTL", 24 * 3600)),
        trading_enabled=_env_bool("VNPY_WEB_TRADING_ENABLED", False),
        live_confirm_ttl=float(os.environ.get("VNPY_WEB_LIVE_CONFIRM_TTL", 120.0)),
        gateway_monitor_interval=float(
            os.environ.get("VNPY_WEB_GATEWAY_MONITOR_INTERVAL", 5.0)
        ),
        gateway_reconnect_delay=float(
            os.environ.get("VNPY_WEB_GATEWAY_RECONNECT_DELAY", 2.0)
        ),
        gateway_reconnect_max_delay=float(
            os.environ.get("VNPY_WEB_GATEWAY_RECONNECT_MAX_DELAY", 60.0)
        ),
        gateway_connect_grace=float(
            os.environ.get("VNPY_WEB_GATEWAY_CONNECT_GRACE", 15.0)
        ),
        strategy_run_monitor_interval=float(
            os.environ.get("VNPY_WEB_STRATEGY_RUN_MONITOR_INTERVAL", 10.0)
        ),
        run_stale_tick_seconds=float(
            os.environ.get("VNPY_WEB_RUN_STALE_TICK_SECONDS", 300.0)
        ),
        run_order_stale_seconds=float(
            os.environ.get("VNPY_WEB_RUN_ORDER_STALE_SECONDS", 300.0)
        ),
        run_reject_window_seconds=float(
            os.environ.get("VNPY_WEB_RUN_REJECT_WINDOW_SECONDS", 300.0)
        ),
        run_reject_threshold=int(
            os.environ.get("VNPY_WEB_RUN_REJECT_THRESHOLD", 5)
        ),
        run_loss_warn_ratio=float(
            os.environ.get("VNPY_WEB_RUN_LOSS_WARN_RATIO", 0.8)
        ),
        max_concurrent_backtests=max_concurrent,
        max_queued_backtests=int(os.environ.get("VNPY_WEB_MAX_QUEUED_BACKTESTS", 20)),
        backtest_timeout=int(os.environ.get("VNPY_WEB_BACKTEST_TIMEOUT", 2 * 3600)),
    )
