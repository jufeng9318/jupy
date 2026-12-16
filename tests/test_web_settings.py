"""
Tests of the global setting service of the web service.

The grouping must match the desktop global config dialog, so that the
web frontend shows the same tabs as the desktop application.
"""


from vnpy.web.services import settings_service


def test_group_name_mapping() -> None:
    """
    The settings must be grouped by their prefix.
    """
    assert settings_service.group_name("font.family") == "font"
    assert settings_service.group_name("font.size") == "font"
    assert settings_service.group_name("language") == "font"
    assert settings_service.group_name("log.level") == "log"
    assert settings_service.group_name("email.server") == "email"
    assert settings_service.group_name("datafeed.name") == "datafeed"
    assert settings_service.group_name("database.name") == "database"

    # A key without a known prefix must not be grouped
    assert settings_service.group_name("unknown.key") == ""


def test_convert_value() -> None:
    """
    The values must be converted into the type of the setting.
    """
    assert settings_service.convert_value(True, "bool") is True
    assert settings_service.convert_value("True", "bool") is True
    assert settings_service.convert_value("False", "bool") is False

    assert settings_service.convert_value("12", "int") == 12
    assert settings_service.convert_value("1.5", "float") == 1.5
    assert settings_service.convert_value(5, "str") == "5"


def test_get_settings_contains_all_groups() -> None:
    """
    Every group of the desktop dialog must be present.
    """
    groups: dict = settings_service.get_settings()

    for name in ["font", "log", "email", "datafeed", "database"]:
        assert name in groups


def test_get_settings_reports_the_type() -> None:
    """
    The type of each setting must be reported.
    """
    groups: dict = settings_service.get_settings()

    assert groups["database"]["database.name"]["type"] == "str"
    assert groups["database"]["database.port"]["type"] == "int"
    assert groups["log"]["log.active"]["type"] == "bool"
    assert groups["font"]["font.size"]["type"] == "int"


def test_get_settings_drops_unknown_keys() -> None:
    """
    A key without a known prefix must not appear in the groups.
    """
    groups: dict = settings_service.get_settings()

    for group in groups.values():
        for field_name in group:
            assert settings_service.group_name(field_name) != ""


def test_connection_tests_restore_the_settings() -> None:
    """
    The connection tests must not modify the global settings.
    """
    from vnpy.trader.setting import SETTINGS

    original: dict = {key: SETTINGS.get(key) for key in SETTINGS}

    settings_service._test_datafeed_sync()
    settings_service._test_database_sync()
    settings_service._test_email_sync()

    for key, value in original.items():
        assert SETTINGS.get(key) == value


def test_wechat_group_and_roundtrip(monkeypatch) -> None:
    """
    The wechat settings use their own file and expose desktop defaults.
    """
    assert settings_service.group_name("wechat.bot_id") == "wechat"

    saved: dict[str, dict] = {}
    monkeypatch.setattr(
        settings_service,
        "load_json",
        lambda filename: dict(saved.get(filename, {}))
    )
    monkeypatch.setattr(
        settings_service,
        "save_json",
        lambda filename, data: saved.__setitem__(filename, dict(data))
    )

    groups: dict = settings_service.get_settings()
    wechat: dict = groups["wechat"]
    assert wechat["wechat.base_url"]["value"] == "https://ilinkai.weixin.qq.com"
    assert wechat["wechat.send_interval"]["value"] == 60
    assert wechat["wechat.send_interval"]["type"] == "int"

    settings_service.save_settings({
        "wechat.bot_id": {"value": "bot-1", "type": "str"},
        "wechat.send_interval": {"value": "30", "type": "int"}
    })

    wechat_file: dict = saved[settings_service.WECHAT_SETTING_FILENAME]
    assert wechat_file["bot_id"] == "bot-1"
    assert wechat_file["send_interval"] == 30
    for key in saved[settings_service.SETTING_FILENAME]:
        assert not key.startswith("wechat.")

    monkeypatch.setattr(
        settings_service,
        "load_json",
        lambda filename: dict(saved.get(filename, {}))
    )
    refreshed: dict = settings_service.get_settings()["wechat"]
    assert refreshed["wechat.bot_id"]["value"] == "bot-1"
    assert refreshed["wechat.send_interval"]["value"] == 30
