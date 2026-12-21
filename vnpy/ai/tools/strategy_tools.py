"""
Tools reading and writing the strategies of the current user.

The write tools never touch the strategy directory on their own. They
create a proposal that waits for an approval, and only the approval path
calls the existing strategy services, which check the source code again.
"""

import re
from typing import Any

from pydantic import BaseModel, Field

from ..errors import ToolError
from .registry import Access, Danger, ToolContext, ToolRegistry


STRATEGY_NAME_PATTERN: re.Pattern[str] = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class StrategyListArgs(BaseModel):
    """
    The arguments of the strategy list tool.
    """

    include_source: bool = Field(default=False, description="是否返回每个策略的源码")


class StrategyNameArgs(BaseModel):
    """
    The arguments of the tools addressing a single strategy.
    """

    name: str = Field(description="策略名称")


class ProposeStrategyArgs(BaseModel):
    """
    The arguments of the strategy proposal tool.
    """

    name: str = Field(description="新策略的名称，使用小写字母、数字和下划线")
    source: str = Field(description="完整的策略源码，必须继承 AlphaStrategy")


class ProposeUpdateArgs(BaseModel):
    """
    The arguments of the strategy update proposal tool.
    """

    name: str = Field(description="要修改的策略名称")
    source: str = Field(description="修改后的完整策略源码")


def list_strategies(
    context: ToolContext,
    include_source: bool = False
) -> dict[str, Any]:
    """
    List the registered strategies of the current user.
    """
    from ..platform import get_strategy_engine

    engine = get_strategy_engine(context.user_id)
    engine.load_setting()

    strategies: list[dict[str, Any]] = []

    for name in engine.get_strategy_names():
        entry: dict[str, Any] = engine.get_strategy(name) or {}

        item: dict[str, Any] = {
            "name": name,
            "class_name": entry.get("class_name", ""),
            "setting": entry.get("setting", {}),
        }

        if include_source:
            try:
                item["source"] = engine.read_source(name)
            except Exception:
                item["source"] = ""

        strategies.append(item)

    return {"strategies": strategies}


def read_strategy_source(context: ToolContext, name: str) -> dict[str, Any]:
    """
    Read the source code of a registered strategy.
    """
    from ..platform import get_strategy_engine

    engine = get_strategy_engine(context.user_id)

    try:
        source: str = engine.read_source(name)
    except Exception as e:
        raise ToolError("not_found", f"读取策略{name}失败：{e}") from e

    return {
        "name": name,
        "source": source,
        "parameters": _safe_parameters(engine, name),
    }


def _safe_parameters(engine: Any, name: str) -> dict[str, Any]:
    """
    Return the editable parameters of a strategy, ignoring the failures.
    """
    try:
        parameters: dict[str, Any] = engine.get_strategy_parameters(name)
        return parameters
    except Exception:
        return {}


def propose_strategy(
    context: ToolContext,
    name: str,
    source: str
) -> dict[str, Any]:
    """
    Propose a new strategy and wait for an approval.

    The source code is checked by the AST guard before it is staged, so an
    unsafe proposal is rejected without touching the disk.
    """
    from ..platform import get_strategy_engine, get_user_ai_path
    from ..proposal import (
        PROPOSAL_KIND_CREATE,
        ProposalError,
        create_proposal,
        format_violations,
    )
    from ..audit import record_generated_code
    from vnpy.web.security.ast_guard import SafetyError, check_strategy_source

    if not STRATEGY_NAME_PATTERN.match(name):
        raise ToolError(
            "invalid_arguments",
            "策略名称只能包含字母、数字和下划线，且不能以数字开头",
        )

    violations = check_strategy_source(source, f"{name}.py")

    if violations:
        record_generated_code(
            get_user_ai_path(context.user_id),
            context.user_id,
            context.session_id,
            source,
            format_violations(violations),
            target_name=name,
        )

        raise ToolError(
            "safety_violation",
            "生成的源码未通过安全检查，请修改后重试",
            {"violations": format_violations(violations)},
        )

    engine = get_strategy_engine(context.user_id)

    if name in engine.get_strategy_names():
        raise ToolError("already_exists", f"策略{name}已存在，请使用修改提案")

    old_source: str = ""

    try:
        proposal = create_proposal(
            get_user_ai_path(context.user_id).joinpath(context.session_id, "proposals"),
            context.session_id,
            PROPOSAL_KIND_CREATE,
            name,
            source,
            old_source,
        )
    except ProposalError as e:
        raise ToolError("proposal_failed", str(e)) from e
    except SafetyError as e:
        raise ToolError(
            "safety_violation",
            "生成的源码未通过安全检查",
            {"violations": format_violations(e.violations)},
        ) from e

    record_generated_code(
        get_user_ai_path(context.user_id),
        context.user_id,
        context.session_id,
        source,
        [],
        proposal_id=proposal["proposal_id"],
        target_name=name,
    )

    return {
        "proposal": {
            "proposal_id": proposal["proposal_id"],
            "kind": proposal["kind"],
            "target_name": name,
            "status": proposal["status"],
            "source_hash": proposal["source_hash"],
            "diff": proposal["diff"],
            "message": "提案已生成，等待用户确认后才会写入策略目录",
        }
    }


def propose_strategy_update(
    context: ToolContext,
    name: str,
    source: str
) -> dict[str, Any]:
    """
    Propose a modification of an existing strategy.
    """
    from ..platform import get_strategy_engine, get_user_ai_path
    from ..proposal import (
        PROPOSAL_KIND_UPDATE,
        ProposalError,
        create_proposal,
        format_violations,
    )
    from ..audit import record_generated_code
    from vnpy.web.security.ast_guard import SafetyError, check_strategy_source

    engine = get_strategy_engine(context.user_id)

    if name not in engine.get_strategy_names():
        raise ToolError("not_found", f"策略{name}不存在")

    try:
        old_source: str = engine.read_source(name)
    except Exception as e:
        raise ToolError("not_found", f"读取策略{name}失败：{e}") from e

    violations = check_strategy_source(source, f"{name}.py")

    if violations:
        record_generated_code(
            get_user_ai_path(context.user_id),
            context.user_id,
            context.session_id,
            source,
            format_violations(violations),
            target_name=name,
        )

        raise ToolError(
            "safety_violation",
            "生成的源码未通过安全检查，请修改后重试",
            {"violations": format_violations(violations)},
        )

    try:
        proposal = create_proposal(
            get_user_ai_path(context.user_id).joinpath(context.session_id, "proposals"),
            context.session_id,
            PROPOSAL_KIND_UPDATE,
            name,
            source,
            old_source,
        )
    except ProposalError as e:
        raise ToolError("proposal_failed", str(e)) from e
    except SafetyError as e:
        raise ToolError(
            "safety_violation",
            "生成的源码未通过安全检查",
            {"violations": format_violations(e.violations)},
        ) from e

    record_generated_code(
        get_user_ai_path(context.user_id),
        context.user_id,
        context.session_id,
        source,
        [],
        proposal_id=proposal["proposal_id"],
        target_name=name,
    )

    return {
        "proposal": {
            "proposal_id": proposal["proposal_id"],
            "kind": proposal["kind"],
            "target_name": name,
            "status": proposal["status"],
            "source_hash": proposal["source_hash"],
            "diff": proposal["diff"],
            "message": "提案已生成，等待用户确认后才会写入策略目录",
        }
    }


def register_strategy_tools(registry: ToolRegistry) -> None:
    """
    Register the strategy tools.
    """
    registry.register(
        name="list_strategies",
        description=(
            "列出当前用户已注册的策略，包含类名与默认参数。"
            "在参考已有策略或修改某个策略之前调用。"
        ),
        args_model=StrategyListArgs,
        handler=list_strategies,
    )
    registry.register(
        name="read_strategy_source",
        description=(
            "读取某个已注册策略的完整源码与可编辑参数。"
            "在修改策略之前必须先读取原始源码，因为提案需要基于原文生成差异。"
        ),
        args_model=StrategyNameArgs,
        handler=read_strategy_source,
    )
    registry.register(
        name="propose_strategy",
        description=(
            "提交一个新策略的源码，生成等待用户确认的提案。"
            "源码必须继承 AlphaStrategy 并实现 on_init、on_bars、on_trade 三个方法。"
            "提交后不会立即写入策略目录，用户确认后才会生效。"
        ),
        args_model=ProposeStrategyArgs,
        handler=propose_strategy,
        access=Access.WRITE,
        danger=Danger.CONFIRM_REQUIRED,
    )
    registry.register(
        name="propose_strategy_update",
        description=(
            "提交对某个已注册策略的修改，生成等待用户确认的提案。"
            "必须先调用 read_strategy_source 读取原始源码。"
            "用户确认后才会覆盖策略文件。"
        ),
        args_model=ProposeUpdateArgs,
        handler=propose_strategy_update,
        access=Access.WRITE,
        danger=Danger.CONFIRM_REQUIRED,
    )
