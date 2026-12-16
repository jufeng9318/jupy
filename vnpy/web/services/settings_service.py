"""
Global setting operations exposed to the web frontend.

The grouping of the settings mirrors the desktop global config dialog,
and the connection tests are executed in a background thread, so that
they never block the event loop.
"""

import asyncio
import smtplib
import traceback
from copy import copy
from typing import Any

from vnpy.trader.setting import SETTING_FILENAME, SETTINGS
from vnpy.trader.utility import load_json, save_json


# The groups of the settings, mirroring the desktop config dialog
SETTING_GROUPS: dict[str, list[str]] = {
    "font": ["font.family", "font.size", "language"],
    "log": ["log.active", "log.level", "log.console", "log.file"],
    "email": [
        "email.server",
        "email.port",
        "email.username",
        "email.password",
        "email.sender",
        "email.receiver"
    ],
    "datafeed": ["datafeed.name", "datafeed.username", "datafeed.password"],
    "database": [
        "database.timezone",
        "database.name",
        "database.database",
        "database.host",
        "database.port",
        "database.user",
        "database.password"
    ],
    "wechat": [
        "wechat.bot_id",
        "wechat.token",
        "wechat.base_url",
        "wechat.user_id",
        "wechat.send_interval"
    ],
}

# The wechat push settings keep using the desktop setting file
WECHAT_SETTING_FILENAME: str = "wechat_setting.json"
WECHAT_SETTING_PREFIX: str = "wechat."
WECHAT_SETTING_DEFAULTS: dict[str, Any] = {
    "bot_id": "",
    "token": "",
    "base_url": "https://ilinkai.weixin.qq.com",
    "user_id": "",
    "send_interval": 60
}


def group_name(field_name: str) -> str:
    """
    Return the group of a specific setting.
    """
    if field_name.startswith("font.") or field_name == "language":
        return "font"

    if field_name.startswith("log."):
        return "log"

    if field_name.startswith("email."):
        return "email"

    if field_name.startswith("datafeed."):
        return "datafeed"

    if field_name.startswith("database."):
        return "database"

    if field_name.startswith(WECHAT_SETTING_PREFIX):
        return "wechat"

    return ""


def get_settings() -> dict[str, Any]:
    """
    Return the settings grouped by their prefix.
    """
    settings: dict = copy(SETTINGS)
    settings.update(load_json(SETTING_FILENAME))

    groups: dict[str, dict[str, Any]] = {name: {} for name in SETTING_GROUPS}

    for field_name, field_value in settings.items():
        name: str = group_name(field_name)

        if not name:
            continue

        groups[name][field_name] = {
            "value": field_value,
            "type": type(field_value).__name__
        }

    wechat_settings: dict = load_json(WECHAT_SETTING_FILENAME)
    for key, default_value in WECHAT_SETTING_DEFAULTS.items():
        wechat_field: str = f"{WECHAT_SETTING_PREFIX}{key}"
        wechat_value: Any = wechat_settings.get(key, default_value)
        groups["wechat"][wechat_field] = {
            "value": wechat_value,
            "type": type(wechat_value).__name__
        }

    return groups


def save_settings(data: dict[str, Any]) -> None:
    """
    Save the settings to the global setting file.
    """
    settings: dict = copy(SETTINGS)
    settings.update(load_json(SETTING_FILENAME))

    wechat_settings: dict = load_json(WECHAT_SETTING_FILENAME)

    for field_name, entry in data.items():
        if not isinstance(entry, dict):
            value: Any = entry
        else:
            raw_value: Any = entry.get("value", "")
            field_type: str = str(entry.get("type", type(raw_value).__name__))
            value = convert_value(raw_value, field_type)

        if field_name.startswith(WECHAT_SETTING_PREFIX):
            wechat_settings[field_name[len(WECHAT_SETTING_PREFIX):]] = value
        else:
            settings[field_name] = value

    save_json(SETTING_FILENAME, settings)
    save_json(WECHAT_SETTING_FILENAME, wechat_settings)


def convert_value(value: Any, field_type: str) -> Any:
    """
    Convert a value into the type of the setting.
    """
    if field_type == "bool":
        if isinstance(value, bool):
            return value
        return str(value) == "True"

    if field_type == "int":
        return int(value)

    if field_type == "float":
        return float(value)

    if field_type == "str":
        return str(value)

    return value


async def test_datafeed() -> dict[str, Any]:
    """
    Test the connection of the datafeed service.
    """
    return await asyncio.to_thread(_test_datafeed_sync)


def _test_datafeed_sync() -> dict[str, Any]:
    """
    Test the datafeed connection in a background thread.
    """
    from vnpy.trader.datafeed import BaseDatafeed, get_datafeed
    import vnpy.trader.datafeed as datafeed_module

    original: dict[str, Any] = {
        key: SETTINGS.get(key) for key in SETTINGS if key.startswith("datafeed.")
    }

    for key, value in original.items():
        SETTINGS[key] = value

    try:
        datafeed_module.datafeed = None
        datafeed: BaseDatafeed = get_datafeed()

        if datafeed.init(output=lambda msg: None):
            return {"ok": True, "message": "数据服务连接成功！"}

        return {"ok": False, "message": "数据服务连接失败，请检查配置信息。"}
    except Exception as e:
        return {"ok": False, "message": f"数据服务连接错误：{str(e)}"}
    finally:
        for key, value in original.items():
            if value is None:
                SETTINGS.pop(key, None)
            else:
                SETTINGS[key] = value

        datafeed_module.datafeed = None


async def test_database() -> dict[str, Any]:
    """
    Test the connection of the database.
    """
    return await asyncio.to_thread(_test_database_sync)


def _test_database_sync() -> dict[str, Any]:
    """
    Test the database connection in a background thread.
    """
    from vnpy.trader.database import BaseDatabase, get_database

    original: dict[str, Any] = {
        key: SETTINGS.get(key) for key in SETTINGS if key.startswith("database.")
    }

    try:
        database: BaseDatabase = get_database()

        if hasattr(database, "db"):
            _ = database.db

        return {"ok": True, "message": "数据库连接成功！"}
    except Exception as e:
        return {"ok": False, "message": f"数据库连接错误：{str(e)}"}
    finally:
        for key, value in original.items():
            if value is None:
                SETTINGS.pop(key, None)
            else:
                SETTINGS[key] = value


async def test_email() -> dict[str, Any]:
    """
    Test the connection of the email server.
    """
    return await asyncio.to_thread(_test_email_sync)


def _test_email_sync() -> dict[str, Any]:
    """
    Test the email connection in a background thread.
    """
    original: dict[str, Any] = {
        key: SETTINGS.get(key) for key in SETTINGS if key.startswith("email.")
    }

    try:
        server: str = SETTINGS["email.server"]
        port: int = SETTINGS["email.port"]
        username: str = SETTINGS["email.username"]
        password: str = SETTINGS["email.password"]
        sender: str = SETTINGS["email.sender"]
        receiver: str = SETTINGS["email.receiver"]

        if not all([server, port, username, password, sender, receiver]):
            return {
                "ok": False,
                "message": "请填写完整的邮件配置信息（服务器、端口、用户名、密码、发件人、收件人）"
            }

        with smtplib.SMTP_SSL(server, port) as smtp:
            smtp.login(username, password)

        return {"ok": True, "message": "邮件服务器连接成功！"}
    except smtplib.SMTPAuthenticationError:
        return {"ok": False, "message": "邮件服务器认证失败，请检查用户名和密码"}
    except smtplib.SMTPConnectError:
        return {
            "ok": False,
            "message": f"无法连接到邮件服务器 {SETTINGS.get('email.server')}:{SETTINGS.get('email.port')}"
        }
    except Exception as e:
        return {"ok": False, "message": f"邮件连接错误：{str(e)}"}
    finally:
        for key, value in original.items():
            if value is None:
                SETTINGS.pop(key, None)
            else:
                SETTINGS[key] = value


def get_error_detail() -> str:
    """
    Return the detail of the last error.
    """
    return traceback.format_exc()
