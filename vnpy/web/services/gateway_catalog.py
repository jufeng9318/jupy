"""
Catalog of the trading gateways supported by VeighNa.

The web service uses this catalog to register the gateway packages that
are installed, and to explain how each interface is installed and
connected even when the package is missing.
"""

from __future__ import annotations

import json
import platform
import subprocess
import sys
from dataclasses import dataclass
from importlib import import_module, invalidate_caches
from importlib.util import find_spec
from typing import Any

from vnpy.trader.engine import MainEngine
from vnpy.trader.locale import _
from vnpy.trader.utility import get_file_path


SettingValue = str | int | float | bool | list[str]


@dataclass(frozen=True)
class GatewaySpec:
    """
    Static description of one trading gateway.
    """

    name: str
    display_name: str
    package: str
    class_name: str
    products: tuple[str, ...]
    platforms: tuple[str, ...]
    fields: dict[str, SettingValue]
    account_hint: str
    notes: str = ""
    builtin: bool = False


def _ctp_fields() -> dict[str, SettingValue]:
    """
    Return the common CTP style connection fields.
    """
    return {
        "用户名": "",
        "密码": "",
        "经纪商代码": "",
        "交易服务器": "",
        "行情服务器": "",
        "产品名称": "",
        "授权编码": "",
    }


# Official trading gateways from the VeighNa documentation and README.
GATEWAY_SPECS: tuple[GatewaySpec, ...] = (
    GatewaySpec(
        name="PAPER",
        display_name="模拟盘",
        package="",
        class_name="PaperGateway",
        products=("模拟盘", "A股", "期货"),
        platforms=("Windows", "Linux", "Mac"),
        fields={
            "初始资金": 1000000.0,
            "手续费率": 0.0003,
        },
        account_hint=_(
            "内置模拟交易接口，无需安装接口包或真实账号，"
            "可通过交易页的模拟行情推送演练下单、撤单与持仓资金变化。"
        ),
        notes=_(
            "模拟盘使用本地内存撮合，不连接任何交易柜台；"
            "服务重启后委托、成交与资金记录会重置。"
        ),
        builtin=True,
    ),
    GatewaySpec(
        name="CTP",
        display_name="CTP",
        package="vnpy_ctp",
        class_name="CtpGateway",
        products=("期货", "期货期权"),
        platforms=("Windows", "Linux"),
        fields={
            **_ctp_fields(),
            "柜台环境": ["实盘", "测试"],
            "产品信息": "",
        },
        account_hint=_(
            "仿真账号可在 SimNow 注册，经纪商代码为 9999；"
            "实盘账号需在期货公司开户后向客户经理申请。"
        ),
        notes=_("交易服务器与行情服务器地址由期货公司或 SimNow 提供，需带 tcp:// 前缀。"),
    ),
    GatewaySpec(
        name="CTPTEST",
        display_name="CTP测试",
        package="vnpy_ctptest",
        class_name="CtptestGateway",
        products=("期货", "期货期权"),
        platforms=("Windows", "Linux"),
        fields=_ctp_fields(),
        account_hint=_("在期货公司开户后，向客户经理申请穿透式接入测试账号。"),
    ),
    GatewaySpec(
        name="MINI",
        display_name="CTP Mini",
        package="vnpy_mini",
        class_name="MiniGateway",
        products=("期货", "期货期权"),
        platforms=("Windows", "Linux"),
        fields=_ctp_fields(),
        account_hint=_("在期货公司开户后，向客户经理申请 CTP Mini 交易权限。"),
    ),
    GatewaySpec(
        name="FEMAS",
        display_name="飞马",
        package="vnpy_femas",
        class_name="FemasGateway",
        products=("期货",),
        platforms=("Windows",),
        fields=_ctp_fields(),
        account_hint=_("在期货公司开户后，向客户经理申请飞马柜台交易权限。"),
    ),
    GatewaySpec(
        name="SOPT",
        display_name="CTP期权",
        package="vnpy_sopt",
        class_name="SoptGateway",
        products=("ETF期权",),
        platforms=("Windows", "Linux"),
        fields=_ctp_fields(),
        account_hint=_("在期货公司开户后，向客户经理申请 ETF 期权交易权限。"),
    ),
    GatewaySpec(
        name="SEC",
        display_name="顶点飞创",
        package="vnpy_sec",
        class_name="SecGateway",
        products=("ETF期权",),
        platforms=("Windows",),
        fields={
            "账号": "",
            "密码": "",
            "行情地址": "",
            "交易地址": "",
            "行情协议": ["TCP", "UDP"],
            "授权码": "",
            "产品号": "",
            "采集类型": ["顶点", "恒生", "金证", "金仕达"],
            "行情压缩": ["N", "Y"],
        },
        account_hint=_("在期货公司开户后，向客户经理申请顶点飞创柜台权限。"),
    ),
    GatewaySpec(
        name="HTS",
        display_name="顶点HTS",
        package="vnpy_hts",
        class_name="HtsGateway",
        products=("ETF期权",),
        platforms=("Windows",),
        fields={
            "账号": "",
            "密码": "",
            "行情地址": "",
            "交易地址": "",
            "行情协议": ["TCP", "UDP"],
            "授权码": "",
            "产品号": "",
            "采集类型": ["顶点", "恒生", "金证", "金仕达"],
            "行情压缩": ["N", "Y"],
        },
        account_hint=_("在期货公司开户后，向客户经理申请顶点 HTS 柜台权限。"),
        notes=_(
            "HTS 仅支持 Windows。连接时不要把用户主目录作为运行目录，"
            "否则行情接口可能异常退出。"
        ),
    ),
    GatewaySpec(
        name="UFT",
        display_name="恒生UFT",
        package="vnpy_uft",
        class_name="UftGateway",
        products=("期货", "ETF期权"),
        platforms=("Windows", "Linux"),
        fields={
            "用户名": "",
            "密码": "",
            "行情服务器": "",
            "交易服务器": "",
            "服务器类型": ["期货", "ETF期权"],
            "产品名称": "",
            "授权编码": "",
            "委托类型": "q",
        },
        account_hint=_("测试账号请通过恒生电子申请。"),
    ),
    GatewaySpec(
        name="ESUNNY",
        display_name="易盛",
        package="vnpy_esunny",
        class_name="EsunnyGateway",
        products=("期货", "黄金TD"),
        platforms=("Windows", "Linux"),
        fields={
            "行情账号": "",
            "行情密码": "",
            "行情服务器": "",
            "行情端口": 0,
            "行情授权码": "",
            "交易账号": "",
            "交易密码": "",
            "交易服务器": "",
            "交易端口": 0,
            "交易产品名称": "",
            "交易授权编码": "",
            "交易系统": ["内盘", "外盘"],
        },
        account_hint=_("测试账号请通过易盛官方网站申请。"),
    ),
    GatewaySpec(
        name="XTP",
        display_name="中泰XTP",
        package="vnpy_xtp",
        class_name="XtpGateway",
        products=("A股", "两融", "ETF期权"),
        platforms=("Windows", "Linux"),
        fields={
            "账号": "",
            "密码": "",
            "客户号": 1,
            "行情地址": "",
            "行情端口": 0,
            "交易地址": "",
            "交易端口": 0,
            "行情协议": ["TCP", "UDP"],
            "日志级别": ["FATAL", "ERROR", "WARNING", "INFO", "DEBUG", "TRACE"],
            "授权码": "",
        },
        account_hint=_("测试账号请通过中泰证券申请。"),
    ),
    GatewaySpec(
        name="HFT",
        display_name="国泰君安统一交易网关",
        package="vnpy_hft",
        class_name="HftGateway",
        products=("A股",),
        platforms=("Windows",),
        fields={
            "交易用户名": "",
            "交易密码": "",
            "交易服务器": "",
            "交易端口": 0,
            "机构代号": "",
            "营业部代号": "",
            "网关": "",
            "行情用户名": "",
            "行情密码": "",
            "行情服务器": "",
            "行情端口": 0,
        },
        account_hint=_("测试账号请通过国泰君安申请。"),
    ),
    GatewaySpec(
        name="TORASTOCK",
        display_name="华鑫奇点股票",
        package="vnpy_tora",
        class_name="ToraStockGateway",
        products=("A股",),
        platforms=("Windows",),
        fields={
            "账号": "",
            "密码": "",
            "行情服务器": "",
            "交易服务器": "",
            "账号类型": ["用户代码", "资金账号"],
            "地址类型": ["前置地址", "FENS地址"],
        },
        account_hint=_("测试账号请通过华鑫证券申请。"),
    ),
    GatewaySpec(
        name="TORAOPTION",
        display_name="华鑫奇点期权",
        package="vnpy_tora",
        class_name="ToraOptionGateway",
        products=("ETF期权",),
        platforms=("Windows",),
        fields={
            "账号": "",
            "密码": "",
            "行情服务器": "",
            "交易服务器": "",
            "账号类型": ["用户代码", "资金账号"],
            "地址类型": ["前置地址", "FENS地址"],
        },
        account_hint=_("测试账号请通过华鑫证券申请。"),
    ),
    GatewaySpec(
        name="OST",
        display_name="东方证券OST",
        package="vnpy_ost",
        class_name="OstGateway",
        products=("A股",),
        platforms=("Windows",),
        fields={
            "用户名": "",
            "密码": "",
            "交易服务器": "",
            "上交所快照地址": "",
            "上交所快照端口": 0,
            "深交所快照地址": "",
            "深交所快照端口": 0,
            "本机ip地址": "",
        },
        account_hint=_("在证券公司开户后，向客户经理申请 OST 交易权限。"),
    ),
    GatewaySpec(
        name="EMT",
        display_name="东方财富EMT",
        package="vnpy_emt",
        class_name="EmtGateway",
        products=("A股",),
        platforms=("Windows", "Linux"),
        fields={
            "账号": "",
            "密码": "",
            "行情地址": "",
            "交易地址": "",
        },
        account_hint=_("在东方财富证券开户后，向客户经理申请 EMT 交易权限。"),
    ),
    GatewaySpec(
        name="IB",
        display_name="盈透证券",
        package="vnpy_ib",
        class_name="IbGateway",
        products=("海外多品种",),
        platforms=("Windows", "Linux", "Mac"),
        fields={
            "TWS地址": "127.0.0.1",
            "TWS端口": 7497,
            "客户号": 1,
            "交易账户": "",
        },
        account_hint=_("在盈透证券开户并入金后，开通 API 权限，并先启动 TWS 或 IB Gateway。"),
        notes=_("IB 合约代码使用 ConId，而不是普通的 Symbol。"),
    ),
    GatewaySpec(
        name="TAP",
        display_name="易盛9.0外盘",
        package="vnpy_tap",
        class_name="TapGateway",
        products=("外盘期货",),
        platforms=("Windows",),
        fields={
            "行情账号": "",
            "行情密码": "",
            "行情服务器": "",
            "行情端口": 0,
            "交易账号": "",
            "交易密码": "",
            "交易服务器": "",
            "交易端口": 0,
            "授权码": "",
        },
        account_hint=_("测试账号请通过易盛官方网站申请。"),
    ),
    GatewaySpec(
        name="DA",
        display_name="直达期货",
        package="vnpy_da",
        class_name="DaGateway",
        products=("外盘期货",),
        platforms=("Windows",),
        fields={
            "用户名": "",
            "密码": "",
            "交易服务器": "",
            "行情服务器": "",
            "授权码": "",
        },
        account_hint=_("在直达期货开户并入金后，开通 API 接入权限。"),
    ),
    GatewaySpec(
        name="ROHON",
        display_name="融航",
        package="vnpy_rohon",
        class_name="RohonGateway",
        products=("期货资管",),
        platforms=("Windows", "Linux"),
        fields=_ctp_fields(),
        account_hint=_("测试账号请通过融航申请。经纪商代码可以包含英文和数字。"),
        notes=_("融航穿透式认证属于中继模式，申请测试时不要选成直连柜台。"),
    ),
    GatewaySpec(
        name="TTS",
        display_name="TTS",
        package="vnpy_tts",
        class_name="TtsGateway",
        products=("期货", "期货期权"),
        platforms=("Windows", "Linux"),
        fields=_ctp_fields(),
        account_hint=_("仿真账号请通过 OpenCTP 平台获取。"),
    ),
    GatewaySpec(
        name="SGIT",
        display_name="飞鼠",
        package="vnpy_sgit",
        class_name="SgitGateway",
        products=("黄金TD",),
        platforms=("Linux",),
        fields={
            "用户名": "",
            "密码": "",
            "交易服务器": "",
            "行情服务器": "",
            "产品名称": "",
            "授权编码": "",
        },
        account_hint=_("请通过黄金现货经纪商获取账号。"),
    ),
    GatewaySpec(
        name="KSGOLD",
        display_name="金仕达黄金",
        package="vnpy_ksgold",
        class_name="KsgoldGateway",
        products=("黄金TD",),
        platforms=("Linux",),
        fields={
            "用户名": "",
            "密码": "",
            "交易服务器": "",
            "行情服务器": "",
            "账号类型": ["银行账号", "黄金账号"],
        },
        account_hint=_("请通过黄金现货经纪商获取账号。"),
    ),
    GatewaySpec(
        name="COMSTAR",
        display_name="中汇亿达Comstar",
        package="vnpy_comstar",
        class_name="ComstarGateway",
        products=("银行间市场",),
        platforms=("Windows",),
        fields={
            "交易服务器": "",
            "用户名": "",
            "密码": "",
            "Key": "",
            "routing_type": 5,
            "valid_until_time": "18:30:00.000",
        },
        account_hint=_("该接口面向券商自营、银行金融市场部等机构，需购买 ComStar 交易接口服务。"),
    ),
    GatewaySpec(
        name="LSTAR",
        display_name="利星资管",
        package="vnpy_lstar",
        class_name="LstarGateway",
        products=("期货资管",),
        platforms=("Windows", "Linux"),
        fields=_ctp_fields(),
        account_hint=_("请通过利星资管申请交易账号。"),
    ),
    GatewaySpec(
        name="JEES",
        display_name="杰宜斯",
        package="vnpy_jees",
        class_name="JeesGateway",
        products=("期货资管",),
        platforms=("Windows", "Linux"),
        fields=_ctp_fields(),
        account_hint=_("请通过杰宜斯申请交易账号。"),
    ),
)


_SPEC_BY_NAME: dict[str, GatewaySpec] = {spec.name: spec for spec in GATEWAY_SPECS}
_ALLOWED_PACKAGES: set[str] = {spec.package for spec in GATEWAY_SPECS if spec.package}


def get_spec(gateway_name: str) -> GatewaySpec | None:
    """
    Return the catalog entry of a gateway name.
    """
    return _SPEC_BY_NAME.get(gateway_name)


def current_platform() -> str:
    """
    Return the platform label used by the catalog.
    """
    system: str = platform.system()

    if system == "Darwin":
        return "Mac"
    if system == "Linux":
        return "Linux"
    if system == "Windows":
        return "Windows"

    return system


def package_installed(package: str) -> bool:
    """
    Return whether a gateway package can be imported.
    """
    try:
        return find_spec(package) is not None
    except (ImportError, ValueError, ModuleNotFoundError):
        return False


def load_gateway_class(spec: GatewaySpec) -> type | None:
    """
    Import the gateway class of a catalog entry.
    """
    try:
        return load_gateway_class_or_raise(spec)
    except Exception:
        return None


def load_gateway_class_or_raise(spec: GatewaySpec) -> type:
    """
    Import the gateway class of a catalog entry or raise a Chinese error.
    """
    try:
        if spec.builtin:
            module = import_module("vnpy.web.services.paper_gateway")
        else:
            module = import_module(spec.package)
        gateway_class: Any = getattr(module, spec.class_name)
    except Exception as e:
        raise ValueError(_("加载接口{}失败：{}").format(spec.name, e)) from e

    if not isinstance(gateway_class, type):
        raise ValueError(_("接口{}的实现无效").format(spec.name))

    return gateway_class


def install_gateway_package(package: str, timeout: int = 600) -> None:
    """
    Install a catalog gateway package into the current Python environment.
    """
    if package not in _ALLOWED_PACKAGES:
        raise ValueError(_("不允许安装该接口包"))

    try:
        result: subprocess.CompletedProcess[str] = subprocess.run(
            [sys.executable, "-m", "pip", "install", package],
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="UTF-8",
            errors="replace",
            check=False
        )
    except subprocess.TimeoutExpired as e:
        raise ValueError(_("安装{}超时").format(package)) from e

    if result.returncode != 0:
        detail: str = (result.stderr or result.stdout or "").strip()
        if len(detail) > 500:
            detail = detail[-500:]
        raise ValueError(_("安装{}失败：{}").format(package, detail or result.returncode))

    invalidate_caches()


def connect_filename(gateway_name: str) -> str:
    """
    Return the json filename used by the desktop connect dialog.
    """
    safe_name: str = "".join(ch for ch in gateway_name.lower() if ch.isalnum() or ch in {"_", "-"})
    if not safe_name:
        raise ValueError(_("接口名称无效"))

    return f"connect_{safe_name}.json"


def load_saved_setting(gateway_name: str) -> dict[str, Any]:
    """
    Load the last saved connection setting without creating a file.
    """
    filepath = get_file_path(connect_filename(gateway_name))

    if not filepath.exists():
        return {}

    with open(filepath, encoding="UTF-8") as f:
        data: Any = json.load(f)

    if not isinstance(data, dict):
        return {}

    return data


def save_saved_setting(gateway_name: str, setting: dict[str, Any]) -> None:
    """
    Persist the connection setting in the trader runtime directory.
    """
    filepath = get_file_path(connect_filename(gateway_name))

    with open(filepath, mode="w", encoding="UTF-8") as f:
        json.dump(setting, f, indent=4, ensure_ascii=False)


def is_secret_field(field_name: str) -> bool:
    """
    Return whether a field should be masked in the user interface.
    """
    return "密码" in field_name


def describe_fields(
    default_setting: dict[str, Any],
    saved_setting: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    """
    Convert a gateway setting dict into form field descriptors.
    """
    saved: dict[str, Any] = saved_setting or {}
    fields: list[dict[str, Any]] = []

    for field_name, field_value in default_setting.items():
        options: list[str] = []
        field_type: str = type(field_value).__name__
        value: Any = field_value

        if isinstance(field_value, list):
            options = [str(item) for item in field_value]
            field_type = "list"
            value = options[0] if options else ""

        if field_name in saved:
            value = saved[field_name]

        fields.append({
            "name": field_name,
            "type": field_type,
            "value": value,
            "options": options,
            "secret": is_secret_field(field_name),
        })

    return fields


def setting_from_fields(fields: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Convert form field descriptors back into a setting dict.
    """
    setting: dict[str, Any] = {}

    for field in fields:
        setting[str(field["name"])] = field.get("value")

    return setting


def gateway_ready(main_engine: MainEngine, gateway_name: str) -> bool:
    """
    Return whether a gateway has already pushed account or contract data.
    """
    for account in main_engine.get_all_accounts():
        if account.gateway_name == gateway_name:
            return True

    for contract in main_engine.get_all_contracts():
        if contract.gateway_name == gateway_name:
            return True

    return False


def build_catalog(main_engine: MainEngine) -> list[dict[str, Any]]:
    """
    Return the gateway catalog with installation and registration status.
    """
    registered: set[str] = set(main_engine.get_all_gateway_names())
    host_platform: str = current_platform()
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()

    for spec in GATEWAY_SPECS:
        installed: bool = True if spec.builtin else package_installed(spec.package)
        is_registered: bool = spec.name in registered
        live_setting: dict[str, Any] = spec.fields
        install_command: str = "" if spec.builtin else f"pip install {spec.package}"

        if is_registered:
            default_setting: dict | None = main_engine.get_default_setting(spec.name)
            if default_setting:
                live_setting = dict(default_setting)

        rows.append({
            "name": spec.name,
            "display_name": spec.display_name,
            "package": spec.package,
            "class_name": spec.class_name,
            "products": list(spec.products),
            "platforms": list(spec.platforms),
            "install_command": install_command,
            "account_hint": spec.account_hint,
            "notes": spec.notes,
            "installed": installed,
            "registered": is_registered,
            "ready": gateway_ready(main_engine, spec.name) if is_registered else False,
            "platform_supported": host_platform in spec.platforms,
            "paper": spec.builtin,
            "fields": describe_fields(live_setting),
        })
        seen.add(spec.name)

    for gateway_name in main_engine.get_all_gateway_names():
        if gateway_name in seen:
            continue

        default_setting = main_engine.get_default_setting(gateway_name) or {}
        rows.append({
            "name": gateway_name,
            "display_name": gateway_name,
            "package": "",
            "class_name": "",
            "products": [],
            "platforms": [],
            "install_command": "",
            "account_hint": _("该接口已在服务中注册，连接字段以接口自身配置为准。"),
            "notes": "",
            "installed": True,
            "registered": True,
            "ready": gateway_ready(main_engine, gateway_name),
            "platform_supported": True,
            "paper": False,
            "fields": describe_fields(dict(default_setting)),
        })

    return rows


def build_form(main_engine: MainEngine, gateway_name: str) -> dict[str, Any]:
    """
    Return the connection form of a gateway.
    """
    catalog: dict[str, dict[str, Any]] = {
        row["name"]: row for row in build_catalog(main_engine)
    }
    row: dict[str, Any] | None = catalog.get(gateway_name)

    if row is None:
        raise ValueError(_("找不到接口{}").format(gateway_name))

    default_setting: dict[str, Any]
    if row["registered"]:
        default_setting = dict(main_engine.get_default_setting(gateway_name) or {})
    else:
        spec: GatewaySpec | None = get_spec(gateway_name)
        default_setting = dict(spec.fields) if spec else {}

    saved_setting: dict[str, Any] = load_saved_setting(gateway_name)
    fields: list[dict[str, Any]] = describe_fields(default_setting, saved_setting)

    return {
        **row,
        "fields": fields,
        "setting": setting_from_fields(fields),
        "connect_file": connect_filename(gateway_name),
    }
