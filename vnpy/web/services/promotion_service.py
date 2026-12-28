"""
Promotion readiness evaluation and acceptance records.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from vnpy.alpha.lab import AlphaLab
from vnpy.strategy_manager.engine import (
    StrategyError,
    compute_data_fingerprint,
)
from vnpy.trader.locale import _

from ..core.paths import (
    get_user_lab_path,
    get_user_promotion_path,
    get_user_promotion_setting_path,
    sanitize_lab_name,
)
from ..core.runtime import get_runtime
from ..security.ast_guard import SafetyError, assert_safe
from .backtest_service import validate_contract_settings


THRESHOLD_KEYS: tuple[str, ...] = (
    "min_total_return",
    "min_sharpe_ratio",
    "max_drawdown_percent",
)
PROMOTION_ID_PATTERN: re.Pattern[str] = re.compile(r"^pr_[A-Za-z0-9]{1,40}$")
PROMOTION_DECISIONS: tuple[str, ...] = ("promote", "defer")
PROMOTION_TARGETS: tuple[str, ...] = ("paper", "live")


class PromotionConflictError(ValueError):
    """
    Raised when the evaluation changed since it was performed.
    """


def _now_iso() -> str:
    """
    Return the current local time in iso format.
    """
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _write_json(path: Path, data: dict[str, Any]) -> None:
    """
    Write a json file atomically with utf-8 encoding.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path = path.with_suffix(path.suffix + ".tmp")

    with open(tmp_path, "w", encoding="UTF-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4, default=str)

    tmp_path.replace(path)


def _item(
    check_id: str,
    category: str,
    title: str,
    status: str,
    message: str,
    evidence: dict[str, Any] | None = None
) -> dict[str, Any]:
    """
    Build one structured check result.
    """
    return {
        "id": check_id,
        "category": category,
        "title": title,
        "status": status,
        "message": message,
        "evidence": dict(evidence or {}),
    }


def _safe_float(value: Any) -> float | None:
    """
    Convert a metric value into a finite float or none.
    """
    if value is None or isinstance(value, bool):
        return None

    try:
        number: float = float(value)
    except (TypeError, ValueError):
        return None

    if number != number or number in (float("inf"), float("-inf")):
        return None

    return number


def load_settings(user_id: str) -> dict[str, float | None]:
    """
    Load the promotion thresholds of a user.
    """
    settings: dict[str, float | None] = {key: None for key in THRESHOLD_KEYS}
    path: Path = get_user_promotion_setting_path(user_id)

    if not path.exists():
        return settings

    try:
        with open(path, encoding="UTF-8") as f:
            data: Any = json.load(f)
    except (json.JSONDecodeError, OSError):
        return settings

    if not isinstance(data, dict):
        return settings

    for key in THRESHOLD_KEYS:
        number: float | None = _safe_float(data.get(key))
        if number is not None and number >= 0:
            settings[key] = number

    return settings


def save_settings(user_id: str, values: dict[str, Any]) -> dict[str, float | None]:
    """
    Update and persist the promotion thresholds of a user.
    """
    settings: dict[str, float | None] = load_settings(user_id)

    for key in THRESHOLD_KEYS:
        if key not in values:
            continue

        raw: Any = values.get(key)
        if raw is None:
            settings[key] = None
            continue

        number: float | None = _safe_float(raw)
        if number is None or number < 0:
            raise ValueError(_("准入阈值{}必须是非负数字").format(key))

        settings[key] = number

    _write_json(get_user_promotion_setting_path(user_id), settings)
    return settings


def evaluate(user_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """
    Evaluate all promotion checks for a strategy candidate.
    """
    runtime = get_runtime()
    strategy_name: str = str(payload.get("strategy_name") or "").strip()
    backtest_run_id: str = str(payload.get("backtest_run_id") or "").strip()
    candidate_run_id: str = str(payload.get("candidate_run_id") or "").strip()
    target: str = str(payload.get("target") or "paper").strip().lower()
    gateway_name: str = str(payload.get("gateway_name") or "").strip()

    if target not in PROMOTION_TARGETS:
        raise ValueError(_("准入目标只能是paper或live"))
    if not backtest_run_id:
        raise ValueError(_("请选择基准回测记录"))
    if not candidate_run_id:
        raise ValueError(_("请选择候选策略运行实例"))

    engine = runtime.get_strategy_engine(user_id)
    meta: dict[str, Any] | None = engine.recorder.load_run(backtest_run_id)
    if meta is None:
        raise LookupError(_("找不到该回测记录"))

    meta_strategy: str = str(meta.get("strategy_name") or "").strip()
    if not strategy_name:
        strategy_name = meta_strategy
    elif meta_strategy and strategy_name != meta_strategy:
        raise ValueError(_("策略名称与基准回测记录不一致"))

    service = runtime.strategy_run_service
    candidate: dict[str, Any] = service.get_run(user_id, candidate_run_id)
    thresholds: dict[str, float | None] = load_settings(user_id)

    checks: list[dict[str, Any]] = []
    lab_name: str = sanitize_lab_name(str(meta.get("lab_name") or "default"))
    vt_symbols: list[str] = [str(item) for item in (meta.get("vt_symbols") or [])]
    lab_path: Path = get_user_lab_path(user_id, lab_name)

    # Data and contract settings
    try:
        validate_contract_settings(str(lab_path), vt_symbols)
        checks.append(_item(
            "data_contract_settings",
            "data",
            "数据与合约参数",
            "pass",
            _("合约参数完整"),
            {"lab_name": lab_name, "vt_symbols": vt_symbols},
        ))
    except Exception as e:
        checks.append(_item(
            "data_contract_settings",
            "data",
            "数据与合约参数",
            "fail",
            str(e),
            {"lab_name": lab_name, "vt_symbols": vt_symbols},
        ))

    # Source safety
    source: str | None = None
    source_error: str = ""

    try:
        source = engine.read_source(strategy_name)
        assert_safe(source, f"{strategy_name}.py")
        engine.load_strategy_class(strategy_name)
        checks.append(_item(
            "source_safety",
            "source",
            "策略源码安全",
            "pass",
            _("策略源码通过安全校验且可加载"),
        ))
    except SafetyError as e:
        source_error = e.build_message()
        checks.append(_item(
            "source_safety",
            "source",
            "策略源码安全",
            "fail",
            source_error,
        ))
    except (StrategyError, ValueError, OSError) as e:
        source_error = str(e)
        checks.append(_item(
            "source_safety",
            "source",
            "策略源码安全",
            "fail",
            source_error,
        ))

    current_source_hash: str = ""
    if source is not None:
        current_source_hash = hashlib.sha1(source.encode("utf-8")).hexdigest()

    # Data fingerprint
    current_data_hash: str = ""
    data_hash_error: str = ""

    try:
        lab: AlphaLab = AlphaLab(str(lab_path))
        use_minute: bool = str(meta.get("interval") or "1m") != "d"
        current_data_hash = compute_data_fingerprint(lab, vt_symbols, use_minute)
    except Exception as e:
        data_hash_error = str(e)

    # Backtest status
    status_value: str = str(meta.get("status") or "")
    if status_value == "success":
        checks.append(_item(
            "backtest_status",
            "backtest",
            "基准回测状态",
            "pass",
            _("基准回测已完成"),
            {"status": status_value},
        ))
    else:
        checks.append(_item(
            "backtest_status",
            "backtest",
            "基准回测状态",
            "fail",
            _("基准回测状态为{}，需要success").format(status_value or _("未知")),
            {"status": status_value},
        ))

    # Backtest metrics
    configured: dict[str, float] = {
        key: float(value)
        for key, value in thresholds.items()
        if value is not None
    }
    stats: dict[str, Any] = engine.recorder.load_stats(backtest_run_id) or {}

    if not configured:
        checks.append(_item(
            "backtest_metrics",
            "backtest",
            "回测指标阈值",
            "pass",
            _("未配置回测指标阈值，仅校验回测状态"),
            {"configured": {}},
        ))
    else:
        actual: dict[str, float | None] = {}
        failures: list[str] = []

        if "min_total_return" in configured:
            value: float | None = _safe_float(stats.get("total_return"))
            actual["total_return"] = value
            if value is None:
                failures.append(_("总收益率缺失"))
            elif value < configured["min_total_return"] - 1e-9:
                failures.append(
                    _("总收益率{}低于阈值{}").format(
                        value, configured["min_total_return"]
                    )
                )

        if "min_sharpe_ratio" in configured:
            value = _safe_float(stats.get("sharpe_ratio"))
            actual["sharpe_ratio"] = value
            if value is None:
                failures.append(_("夏普比率缺失"))
            elif value < configured["min_sharpe_ratio"] - 1e-9:
                failures.append(
                    _("夏普比率{}低于阈值{}").format(
                        value, configured["min_sharpe_ratio"]
                    )
                )

        if "max_drawdown_percent" in configured:
            value = _safe_float(stats.get("max_ddpercent"))
            actual["max_ddpercent"] = value
            if value is None:
                failures.append(_("最大回撤缺失"))
            elif abs(value) > configured["max_drawdown_percent"] + 1e-9:
                failures.append(
                    _("最大回撤{}超过阈值{}").format(
                        abs(value), configured["max_drawdown_percent"]
                    )
                )

        if failures:
            checks.append(_item(
                "backtest_metrics",
                "backtest",
                "回测指标阈值",
                "fail",
                "；".join(failures),
                {"actual": actual, "thresholds": configured},
            ))
        else:
            checks.append(_item(
                "backtest_metrics",
                "backtest",
                "回测指标阈值",
                "pass",
                _("回测指标满足已配置阈值"),
                {"actual": actual, "thresholds": configured},
            ))

    # Source consistency
    baseline_source_hash: str = str(meta.get("source_hash") or "")
    if baseline_source_hash and current_source_hash == baseline_source_hash:
        checks.append(_item(
            "source_consistency",
            "source",
            "源码一致性",
            "pass",
            _("当前源码与基准回测一致"),
            {"current_hash": current_source_hash},
        ))
    else:
        checks.append(_item(
            "source_consistency",
            "source",
            "源码一致性",
            "fail",
            _("当前源码哈希与回测记录不一致，请重新回测"),
            {
                "current_hash": current_source_hash,
                "source_hash": baseline_source_hash,
                "source_error": source_error,
            },
        ))

    # Data consistency
    baseline_data_hash: str = str(meta.get("data_hash") or "")
    if data_hash_error:
        checks.append(_item(
            "data_consistency",
            "data",
            "数据一致性",
            "warn",
            _("无法计算当前数据指纹：{}").format(data_hash_error),
            {"current_data_hash": current_data_hash, "data_hash": baseline_data_hash},
        ))
    elif baseline_data_hash and current_data_hash == baseline_data_hash:
        checks.append(_item(
            "data_consistency",
            "data",
            "数据一致性",
            "pass",
            _("当前数据指纹与基准回测一致"),
            {"current_data_hash": current_data_hash},
        ))
    else:
        checks.append(_item(
            "data_consistency",
            "data",
            "数据一致性",
            "warn",
            _("数据文件指纹已变化，请确认样本外验证结论"),
            {
                "current_data_hash": current_data_hash,
                "data_hash": baseline_data_hash,
            },
        ))

    # Candidate run configuration
    mismatches: list[str] = []
    meta_symbols: list[str] = sorted(vt_symbols)
    candidate_symbols: list[str] = sorted(str(item) for item in (candidate.get("vt_symbols") or []))

    if str(candidate.get("strategy_name") or "") != strategy_name:
        mismatches.append("strategy_name")
    if candidate_symbols != meta_symbols:
        mismatches.append("vt_symbols")
    if str(candidate.get("interval") or "") != str(meta.get("interval") or ""):
        mismatches.append("interval")
    if sanitize_lab_name(str(candidate.get("lab_name") or "default")) != lab_name:
        mismatches.append("lab_name")
    if str(candidate.get("signal_name") or "") != str(meta.get("signal_name") or ""):
        mismatches.append("signal_name")
    if dict(candidate.get("setting") or {}) != dict(meta.get("setting") or {}):
        mismatches.append("setting")

    if mismatches:
        checks.append(_item(
            "run_config_match",
            "run",
            "试运行配置一致性",
            "fail",
            _("候选运行与基准回测配置不一致：{}").format("、".join(mismatches)),
            {
                "fields": mismatches,
                "expected": {
                    "strategy_name": strategy_name,
                    "vt_symbols": meta_symbols,
                    "interval": str(meta.get("interval") or ""),
                    "lab_name": lab_name,
                    "signal_name": str(meta.get("signal_name") or ""),
                    "setting": dict(meta.get("setting") or {}),
                },
                "actual": {
                    "strategy_name": str(candidate.get("strategy_name") or ""),
                    "vt_symbols": candidate_symbols,
                    "interval": str(candidate.get("interval") or ""),
                    "lab_name": str(candidate.get("lab_name") or "default"),
                    "signal_name": str(candidate.get("signal_name") or ""),
                    "setting": dict(candidate.get("setting") or {}),
                },
            },
        ))
    else:
        checks.append(_item(
            "run_config_match",
            "run",
            "试运行配置一致性",
            "pass",
            _("候选运行配置与基准回测一致"),
        ))

    # Candidate run activity
    bars_processed: int = int(candidate.get("bars_processed", 0) or 0)
    if bars_processed > 0:
        checks.append(_item(
            "run_activity",
            "run",
            "试运行活动",
            "pass",
            _("候选运行已处理{}根K线").format(bars_processed),
            {"bars_processed": bars_processed},
        ))
    else:
        checks.append(_item(
            "run_activity",
            "run",
            "试运行活动",
            "fail",
            _("候选运行尚未处理任何K线，请先用模拟行情驱动策略运行"),
            {"bars_processed": bars_processed},
        ))

    # Candidate reconciliation
    reconciliation: dict[str, Any] = service.get_reconciliation(
        user_id, candidate_run_id
    )
    matches: list[Any] = list(reconciliation.get("matches") or [])
    diffs: list[dict[str, Any]] = []

    for match in matches:
        if not isinstance(match, dict):
            continue
        try:
            diff: float = float(match.get("diff", 0) or 0)
        except (TypeError, ValueError):
            diff = 0.0
        if abs(diff) > 1e-9:
            diffs.append(dict(match))

    anomalies: list[Any] = list(reconciliation.get("anomalies") or [])

    if reconciliation.get("skipped") or diffs or anomalies:
        checks.append(_item(
            "run_reconciliation",
            "run",
            "策略级对账",
            "fail",
            _("策略级对账存在差异或账本异常；模拟盘为共享账户，请先排除同账户其它策略或手动持仓"),
            {
                "diffs": diffs,
                "anomalies": anomalies,
                "skipped": bool(reconciliation.get("skipped", False)),
            },
        ))
    else:
        checks.append(_item(
            "run_reconciliation",
            "run",
            "策略级对账",
            "pass",
            _("策略级对账一致"),
        ))

    # Candidate risk limits
    risk: dict[str, Any] = dict(candidate.get("risk") or {})
    max_position: float = float(risk.get("max_position", 0) or 0)
    max_daily_loss: float = float(risk.get("max_daily_loss", 0) or 0)
    max_order_volume: float = float(risk.get("max_order_volume", 0) or 0)
    max_orders_per_minute: int = int(risk.get("max_orders_per_minute", 0) or 0)

    missing_limits: list[str] = []
    if max_position <= 0:
        missing_limits.append("max_position")
    if max_daily_loss <= 0:
        missing_limits.append("max_daily_loss")

    warn_limits: list[str] = []
    if max_order_volume <= 0:
        warn_limits.append("max_order_volume")
    if max_orders_per_minute <= 0:
        warn_limits.append("max_orders_per_minute")

    risk_evidence: dict[str, Any] = {
        "risk": risk,
        "missing_limits": missing_limits,
        "warn_limits": warn_limits,
    }

    if missing_limits:
        checks.append(_item(
            "run_risk_limits",
            "run",
            "风控限额",
            "fail",
            _("关键风控限额未启用：{}").format("、".join(missing_limits)),
            risk_evidence,
        ))
    elif warn_limits:
        checks.append(_item(
            "run_risk_limits",
            "run",
            "风控限额",
            "warn",
            _("部分风控限额未启用：{}").format("、".join(warn_limits)),
            risk_evidence,
        ))
    else:
        checks.append(_item(
            "run_risk_limits",
            "run",
            "风控限额",
            "pass",
            _("风控限额已启用"),
            risk_evidence,
        ))

    # Live target environment checks
    if target == "live":
        if bool(runtime.config.trading_enabled):
            checks.append(_item(
                "live_trading_switch",
                "live",
                "实盘交易开关",
                "pass",
                _("实盘交易开关已开启"),
            ))
        else:
            checks.append(_item(
                "live_trading_switch",
                "live",
                "实盘交易开关",
                "fail",
                _("实盘交易开关未开启，需要设置VNPY_WEB_TRADING_ENABLED=1"),
            ))

        if not gateway_name:
            checks.append(_item(
                "live_gateway_added",
                "live",
                "实盘网关",
                "fail",
                _("未指定实盘网关"),
            ))
        elif gateway_name in runtime.main_engine.gateways:
            checks.append(_item(
                "live_gateway_added",
                "live",
                "实盘网关",
                "pass",
                _("实盘网关{}已添加").format(gateway_name),
                {"gateway_name": gateway_name},
            ))
        else:
            checks.append(_item(
                "live_gateway_added",
                "live",
                "实盘网关",
                "fail",
                _("实盘网关{}尚未添加").format(gateway_name),
                {"gateway_name": gateway_name},
            ))

        if not bool(runtime.trading_halted):
            checks.append(_item(
                "live_no_halt",
                "live",
                "紧急停止状态",
                "pass",
                _("当前未处于紧急停止状态"),
            ))
        else:
            checks.append(_item(
                "live_no_halt",
                "live",
                "紧急停止状态",
                "fail",
                _("当前处于紧急停止状态，需先解除"),
            ))

    fail_count: int = sum(1 for item in checks if item["status"] == "fail")
    warn_count: int = sum(1 for item in checks if item["status"] == "warn")
    checked_at: str = _now_iso()

    fingerprint_payload: dict[str, Any] = {
        "strategy_name": strategy_name,
        "backtest_run_id": backtest_run_id,
        "candidate_run_id": candidate_run_id,
        "target": target,
        "gateway_name": gateway_name,
        "thresholds": thresholds,
        "current_source_hash": current_source_hash,
        "current_data_hash": current_data_hash,
        "candidate": {
            key: candidate.get(key)
            for key in (
                "strategy_name",
                "vt_symbols",
                "interval",
                "lab_name",
                "signal_name",
                "setting",
                "risk",
                "status",
                "bars_processed",
                "updated_at",
            )
        },
        "checks": checks,
    }
    fingerprint: str = hashlib.sha1(
        json.dumps(
            fingerprint_payload,
            sort_keys=True,
            ensure_ascii=False,
            default=str,
        ).encode("utf-8")
    ).hexdigest()

    return {
        "checked_at": checked_at,
        "inputs": {
            "strategy_name": strategy_name,
            "backtest_run_id": backtest_run_id,
            "candidate_run_id": candidate_run_id,
            "target": target,
            "gateway_name": gateway_name,
        },
        "thresholds": thresholds,
        "checks": checks,
        "ready": fail_count == 0,
        "fail_count": fail_count,
        "warn_count": warn_count,
        "fingerprint": fingerprint,
    }


def _summarize(record: dict[str, Any]) -> dict[str, Any]:
    """
    Build a short summary of a promotion record.
    """
    checks: list[Any] = list(record.get("checks") or [])
    override: dict[str, Any] = dict(record.get("override") or {})
    return {
        "promotion_id": str(record.get("promotion_id") or ""),
        "strategy_name": str(record.get("strategy_name") or ""),
        "backtest_run_id": str(record.get("backtest_run_id") or ""),
        "candidate_run_id": str(record.get("candidate_run_id") or ""),
        "target": str(record.get("target") or ""),
        "decision": str(record.get("decision") or ""),
        "created_at": str(record.get("created_at") or ""),
        "operator": str(record.get("operator") or ""),
        "override_used": bool(override.get("used", False)),
        "fail_count": sum(
            1 for item in checks
            if isinstance(item, dict) and item.get("status") == "fail"
        ),
        "warn_count": sum(
            1 for item in checks
            if isinstance(item, dict) and item.get("status") == "warn"
        ),
        "note": str(record.get("note") or ""),
    }


def create_record(
    user_id: str,
    payload: dict[str, Any],
    role: str
) -> dict[str, Any]:
    """
    Validate the evaluation and persist an immutable promotion record.
    """
    decision: str = str(payload.get("decision") or "").strip().lower()
    if decision not in PROMOTION_DECISIONS:
        raise ValueError(_("请选择上线决定promote或defer"))

    evaluation: dict[str, Any] = evaluate(user_id, payload)
    expected_fingerprint: str = str(payload.get("fingerprint") or "").strip()

    if not expected_fingerprint or expected_fingerprint != evaluation["fingerprint"]:
        raise PromotionConflictError(_("检查结果已过期，请重新执行准入检查"))

    failed_ids: list[str] = [
        str(item["id"])
        for item in evaluation["checks"]
        if item["status"] == "fail"
    ]

    if decision == "promote" and failed_ids:
        override_flag: bool = bool(payload.get("override", False))
        reason: str = str(payload.get("override_reason") or "").strip()

        if not override_flag:
            raise ValueError(
                _("准入检查存在未通过项：{}，无法记录上线决定").format(
                    "、".join(failed_ids)
                )
            )
        if role != "admin":
            raise PermissionError(_("只有管理员可以豁免未通过的准入检查项"))
        if not reason:
            raise ValueError(_("豁免未通过的准入检查项必须填写原因"))

        override: dict[str, Any] = {
            "used": True,
            "reason": reason,
            "by": user_id,
            "waived_checks": failed_ids,
        }
    else:
        override = {
            "used": False,
            "reason": "",
            "by": "",
            "waived_checks": [],
        }

    inputs: dict[str, Any] = evaluation["inputs"]
    service = get_runtime().strategy_run_service
    candidate: dict[str, Any] = service.get_run(
        user_id, str(inputs["candidate_run_id"])
    )

    promotion_id: str = f"pr_{uuid.uuid4().hex[:12]}"
    record: dict[str, Any] = {
        "promotion_id": promotion_id,
        "user_id": user_id,
        "strategy_name": inputs["strategy_name"],
        "backtest_run_id": inputs["backtest_run_id"],
        "candidate_run_id": inputs["candidate_run_id"],
        "target": inputs["target"],
        "gateway_name": inputs["gateway_name"],
        "decision": decision,
        "note": str(payload.get("note") or "").strip(),
        "risk": dict(candidate.get("risk") or {}),
        "checks": evaluation["checks"],
        "thresholds": evaluation["thresholds"],
        "ready": evaluation["ready"],
        "fingerprint": evaluation["fingerprint"],
        "override": override,
        "created_at": _now_iso(),
        "operator": user_id,
    }

    path: Path = get_user_promotion_path(user_id).joinpath(
        f"{promotion_id}.json"
    )
    _write_json(path, record)
    return record


def list_records(
    user_id: str,
    strategy_name: str = "",
    backtest_run_id: str = "",
    candidate_run_id: str = ""
) -> list[dict[str, Any]]:
    """
    Return the promotion records of a user with optional filters.
    """
    directory: Path = get_user_promotion_path(user_id)
    summaries: list[dict[str, Any]] = []

    for path in sorted(directory.glob("pr_*.json")):
        if not PROMOTION_ID_PATTERN.fullmatch(path.stem):
            continue

        try:
            with open(path, encoding="UTF-8") as f:
                data: Any = json.load(f)
        except (json.JSONDecodeError, OSError):
            continue

        if not isinstance(data, dict):
            continue
        if strategy_name and str(data.get("strategy_name") or "") != strategy_name:
            continue
        if backtest_run_id and str(data.get("backtest_run_id") or "") != backtest_run_id:
            continue
        if candidate_run_id and str(data.get("candidate_run_id") or "") != candidate_run_id:
            continue

        summaries.append(_summarize(data))

    summaries.sort(key=lambda item: str(item.get("created_at", "")), reverse=True)
    return summaries


def get_record(user_id: str, promotion_id: str) -> dict[str, Any]:
    """
    Return one promotion record of a user.
    """
    if not PROMOTION_ID_PATTERN.fullmatch(promotion_id):
        raise LookupError(_("找不到该验收记录"))

    path: Path = get_user_promotion_path(user_id).joinpath(
        f"{promotion_id}.json"
    )

    if not path.exists():
        raise LookupError(_("找不到该验收记录"))

    try:
        with open(path, encoding="UTF-8") as f:
            data: Any = json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        raise LookupError(_("找不到该验收记录")) from e

    if not isinstance(data, dict):
        raise LookupError(_("找不到该验收记录"))

    return data


def latest_summary(
    user_id: str,
    backtest_run_id: str = "",
    candidate_run_id: str = ""
) -> dict[str, Any] | None:
    """
    Return the latest promotion summary matching the given link.
    """
    if not backtest_run_id and not candidate_run_id:
        return None

    records: list[dict[str, Any]] = list_records(
        user_id,
        backtest_run_id=backtest_run_id,
        candidate_run_id=candidate_run_id,
    )

    if not records:
        return None

    record: dict[str, Any] = records[0]
    return {
        "promotion_id": record["promotion_id"],
        "decision": record["decision"],
        "target": record["target"],
        "created_at": record["created_at"],
        "override_used": record["override_used"],
        "strategy_name": record["strategy_name"],
    }
