"""
Configuration of the AI assistant.

The configuration is stored per user, so that two users of the same
deployment never share a model account. The api key is kept in a file
with restrictive permissions and never reaches the logs or the archives.
"""

import os
import stat
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


AI_SETTING_FILENAME: str = "ai_setting.json"

# The default model service, the base url can point to any OpenAI
# compatible service, including a local deployment
DEFAULT_BASE_URL: str = "https://api.openai.com/v1"

DEFAULT_MODEL: str = "gpt-4o-mini"

DEFAULT_MAX_STEPS: int = 12

DEFAULT_TIMEOUT: int = 120

DEFAULT_TEMPERATURE: float = 0.2

# The maximum number of tokens a single turn of the conversation may use
DEFAULT_TOKEN_BUDGET: int = 200_000


class AiConfig(BaseModel):
    """
    The configuration of the model service.
    """

    base_url: str = Field(default=DEFAULT_BASE_URL)
    api_key: str = Field(default="")
    model: str = Field(default=DEFAULT_MODEL)
    timeout: int = Field(default=DEFAULT_TIMEOUT)
    max_steps: int = Field(default=DEFAULT_MAX_STEPS)
    temperature: float = Field(default=DEFAULT_TEMPERATURE)
    token_budget: int = Field(default=DEFAULT_TOKEN_BUDGET)

    @property
    def configured(self) -> bool:
        """
        Tell whether the model service can be reached.
        """
        return bool(self.base_url and self.api_key and self.model)

    def safe_dict(self) -> dict[str, Any]:
        """
        Return the configuration without the api key.
        """
        return {
            "base_url": self.base_url,
            "model": self.model,
            "timeout": self.timeout,
            "max_steps": self.max_steps,
            "temperature": self.temperature,
            "token_budget": self.token_budget,
            "configured": self.configured,
            "api_key_set": bool(self.api_key),
        }


def get_ai_setting_path(user_root: Path) -> Path:
    """
    Return the path of the ai setting file of a user.
    """
    return Path(user_root).joinpath(AI_SETTING_FILENAME)


def load_ai_config(user_root: Path) -> AiConfig:
    """
    Load the configuration of the model service of a user.

    The environment variables take precedence, so that a deployment can
    inject the api key without writing it to the disk.
    """
    import json

    path: Path = get_ai_setting_path(user_root)
    data: dict[str, Any] = {}

    if path.exists():
        try:
            with open(path, encoding="UTF-8") as f:
                loaded: Any = json.load(f)
        except (json.JSONDecodeError, OSError):
            loaded = {}

        if isinstance(loaded, dict):
            data = loaded

    env_base_url: str = os.environ.get("VNPY_AI_BASE_URL", "")
    env_api_key: str = os.environ.get("VNPY_AI_API_KEY", "")
    env_model: str = os.environ.get("VNPY_AI_MODEL", "")

    if env_base_url:
        data["base_url"] = env_base_url

    if env_api_key:
        data["api_key"] = env_api_key

    if env_model:
        data["model"] = env_model

    known: set[str] = set(AiConfig.model_fields.keys())
    filtered: dict[str, Any] = {
        key: value for key, value in data.items() if key in known
    }

    return AiConfig(**filtered)


def save_ai_config(user_root: Path, config: AiConfig) -> None:
    """
    Save the configuration of the model service of a user.
    """
    import json

    path: Path = get_ai_setting_path(user_root)
    path.parent.mkdir(parents=True, exist_ok=True)

    data: dict[str, Any] = config.model_dump()

    with open(path, mode="w+", encoding="UTF-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

    try:
        path.chmod(stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass
