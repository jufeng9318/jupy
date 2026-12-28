"""
Path helpers for the multi tenant layout of the web service.

The layout under the data root is::

    <data_root>/
    ├── users/
    │   └── <user_id>/
    │       ├── user.json
    │       ├── strategy_manager/
    │       │   ├── strategies.json
    │       │   ├── strategies/<name>.py
    │       │   └── runs/
    │       └── lab/<lab_name>/
    └── shared/
        └── lab/
"""

import json
import re
import uuid
from pathlib import Path
from typing import Any

from vnpy.trader.locale import _
from vnpy.trader.utility import get_folder_path


USER_FILENAME: str = "user.json"
LAB_NAME_PATTERN: re.Pattern[str] = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def get_data_root() -> Path:
    """
    Return the root directory holding all web data.

    The configuration of the active runtime takes precedence, so that a
    test client created with an isolated data root never touches the
    real runtime directory.
    """
    from .config import get_config
    from .runtime import peek_runtime

    runtime = peek_runtime()
    root: Path = runtime.config.data_root if runtime else get_config().data_root

    root.mkdir(parents=True, exist_ok=True)
    return root


def get_user_root(user_id: str) -> Path:
    """
    Return the root directory of a specific user.
    """
    path: Path = get_data_root().joinpath("users", user_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_user_strategy_manager_path(user_id: str) -> Path:
    """
    Return the strategy manager directory of a specific user.
    """
    path: Path = get_user_root(user_id).joinpath("strategy_manager")
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_user_strategy_run_path(user_id: str) -> Path:
    """
    Return the live strategy run directory of a specific user.
    """
    path: Path = get_user_root(user_id).joinpath("strategy_runs")
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_user_promotion_path(user_id: str) -> Path:
    """
    Return the promotion record directory of a specific user.
    """
    path: Path = get_user_root(user_id).joinpath("strategy_promotions")
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_user_promotion_setting_path(user_id: str) -> Path:
    """
    Return the promotion threshold setting file of a specific user.
    """
    return get_user_root(user_id).joinpath("promotion_setting.json")


def get_user_ai_path(user_id: str) -> Path:
    """
    Return the ai session directory of a specific user.
    """
    path: Path = get_user_root(user_id).joinpath("ai_sessions")
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_user_support_path(user_id: str) -> Path:
    """
    Return the customer support session directory of a specific user.
    """
    path: Path = get_user_root(user_id).joinpath("ai_support")
    path.mkdir(parents=True, exist_ok=True)
    return path


def sanitize_lab_name(lab_name: str) -> str:
    """
    Validate a lab name used as a single directory name.

    The name is part of a filesystem path, so path separators and
    relative components must never be accepted.
    """
    name: str = lab_name.strip()

    if not name:
        return "default"

    if not LAB_NAME_PATTERN.fullmatch(name):
        raise ValueError(
            _("数据目录名称只能包含字母、数字、下划线或短横线，且不超过64个字符")
        )

    return name


def get_user_lab_path(user_id: str, lab_name: str = "default") -> Path:
    """
    Return the alpha lab directory of a specific user.
    """
    path: Path = get_user_root(user_id).joinpath("lab", sanitize_lab_name(lab_name))
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_shared_lab_path() -> Path:
    """
    Return the shared alpha lab directory.
    """
    path: Path = get_data_root().joinpath("shared", "lab")
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_user_file(user_id: str) -> Path:
    """
    Return the user profile file path.
    """
    return get_user_root(user_id).joinpath(USER_FILENAME)


def load_user_profile(user_id: str) -> dict:
    """
    Load the profile of a specific user.
    """
    path: Path = get_user_file(user_id)

    if not path.exists():
        return {}

    try:
        with open(path, encoding="UTF-8") as f:
            data: Any = json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}

    return data if isinstance(data, dict) else {}


def save_user_profile(user_id: str, profile: dict) -> None:
    """
    Save the profile of a specific user.
    """
    path: Path = get_user_file(user_id)

    with open(path, mode="w+", encoding="UTF-8") as f:
        json.dump(profile, f, indent=4, ensure_ascii=False)


def list_users() -> list[str]:
    """
    Return the ids of all registered users.
    """
    users_root: Path = get_data_root().joinpath("users")

    if not users_root.exists():
        return []

    return sorted(
        item.name for item in users_root.iterdir()
        if item.is_dir()
    )


def new_user_id() -> str:
    """
    Generate a new unique user id.
    """
    return uuid.uuid4().hex


def get_default_trader_dir() -> Path:
    """
    Return the default runtime directory of the trading platform.
    """
    return get_folder_path("web")
