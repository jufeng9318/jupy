"""
Tool contract layer of the AI assistant.

Every capability exposed to a model is described by a ``ToolSpec``. The
registry is the single source of truth shared by the web panel and by the
MCP server, so both frontends always offer exactly the same tools.

A tool declares two independent properties:

* ``access``: ``read`` tools only inspect the platform, ``write`` tools
  change it;
* ``danger``: tools marked ``confirm_required`` must be approved by a
  human before they are executed.
"""

import json
import inspect
from enum import Enum
from dataclasses import dataclass, field
from typing import Any
from collections.abc import Callable

from pydantic import BaseModel, ValidationError

from ..errors import ToolError


class Access(str, Enum):
    """
    The permission level of a tool.
    """

    READ = "read"
    WRITE = "write"


class Danger(str, Enum):
    """
    The danger level of a tool.
    """

    NONE = "none"
    CONFIRM_REQUIRED = "confirm_required"


@dataclass(frozen=True)
class ToolContext:
    """
    The context a tool is executed in.

    The context carries the identity of the user, so that a tool can
    never read or write the data of another user.
    """

    user_id: str
    session_id: str = ""
    client: str = "web"
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolSpec:
    """
    The description of a single tool.
    """

    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[..., Any]
    access: Access = Access.READ
    danger: Danger = Danger.NONE
    timeout: float = 60.0
    args_model: type[BaseModel] | None = None

    def to_openai_schema(self) -> dict[str, Any]:
        """
        Return the tool declaration of the OpenAI compatible protocol.
        """
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    def to_dict(self) -> dict[str, Any]:
        """
        Return the json serializable form of the specification.
        """
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
            "access": self.access.value,
            "danger": self.danger.value,
            "timeout": self.timeout,
        }


def _inline_refs(schema: dict[str, Any]) -> dict[str, Any]:
    """
    Inline the definitions referenced by a json schema.

    Some model services only accept a flat schema, so the references of
    the generated schema are resolved before the schema is handed out.
    """
    defs: dict[str, Any] = schema.get("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, dict):
            ref: str = node.get("$ref", "")

            if ref.startswith("#/$defs/"):
                name: str = ref[len("#/$defs/"):]
                target: Any = defs.get(name, {})
                extra: dict[str, Any] = {
                    key: value for key, value in node.items()
                    if key != "$ref"
                }

                if isinstance(target, dict):
                    resolved: Any = resolve(target)

                    if isinstance(resolved, dict):
                        merged: dict[str, Any] = dict(resolved)
                        merged.update(extra)
                        return merged

                return extra

            return {key: resolve(value) for key, value in node.items()}

        if isinstance(node, list):
            return [resolve(item) for item in node]

        return node

    resolved: dict[str, Any] = resolve(schema)

    if isinstance(resolved, dict):
        resolved.pop("$defs", None)

    return resolved if isinstance(resolved, dict) else {}


def build_parameters_schema(model: type[BaseModel]) -> dict[str, Any]:
    """
    Build the json schema of the arguments of a tool.

    The schema is generated from the pydantic model of the arguments, so
    that the validation of the model and the schema given to the model
    never drift apart.
    """
    if model is BaseModel:
        return {"type": "object", "properties": {}, "required": []}

    schema: dict[str, Any] = model.model_json_schema()
    schema = _inline_refs(schema)
    schema.pop("title", None)

    properties: dict[str, Any] = schema.get("properties", {})
    schema["properties"] = properties
    schema.setdefault("type", "object")
    schema.setdefault("required", [])

    for definition in properties.values():
        if isinstance(definition, dict):
            definition.pop("title", None)

    return schema


class ToolRegistry:
    """
    The registry of the tools available to the AI assistant.
    """

    def __init__(self) -> None:
        """
        Constructor.
        """
        self.specs: dict[str, ToolSpec] = {}

    def register(
        self,
        name: str,
        description: str,
        args_model: type[BaseModel],
        handler: Callable[..., Any],
        access: Access = Access.READ,
        danger: Danger = Danger.NONE,
        timeout: float = 60.0
    ) -> ToolSpec:
        """
        Register a tool built from a pydantic argument model.
        """
        if name in self.specs:
            raise ToolError("duplicate_tool", f"工具{name}已注册")

        spec: ToolSpec = ToolSpec(
            name=name,
            description=description,
            parameters=build_parameters_schema(args_model),
            handler=handler,
            access=access,
            danger=danger,
            timeout=timeout,
            args_model=args_model,
        )
        self.specs[name] = spec
        return spec

    def get(self, name: str) -> ToolSpec:
        """
        Return a registered tool.
        """
        spec: ToolSpec | None = self.specs.get(name, None)

        if spec is None:
            raise ToolError(
                "unknown_tool",
                f"找不到工具{name}"
            )

        return spec

    def list_specs(self, access: Access | None = None) -> list[ToolSpec]:
        """
        Return the registered tools, optionally filtered by access.
        """
        specs: list[ToolSpec] = list(self.specs.values())

        if access is not None:
            specs = [spec for spec in specs if spec.access == access]

        return sorted(specs, key=lambda spec: spec.name)

    def list_schemas(self, access: Access | None = None) -> list[dict[str, Any]]:
        """
        Return the OpenAI compatible declarations of the tools.
        """
        return [
            spec.to_openai_schema()
            for spec in self.list_specs(access)
        ]

    def list_dicts(self, access: Access | None = None) -> list[dict[str, Any]]:
        """
        Return the json serializable form of the tools.
        """
        return [
            spec.to_dict()
            for spec in self.list_specs(access)
        ]

    async def invoke(
        self,
        name: str,
        arguments: dict[str, Any],
        context: ToolContext
    ) -> dict[str, Any]:
        """
        Execute a tool and return its result.

        The arguments are validated by the pydantic model of the tool, so
        a malformed call is reported as a tool error instead of raising
        an exception into the agent loop.
        """
        spec: ToolSpec = self.get(name)

        if not isinstance(arguments, dict):
            raise ToolError("invalid_arguments", f"工具{name}的参数必须是对象")

        if spec.args_model is not None and spec.args_model is not BaseModel:
            try:
                validated: BaseModel = spec.args_model.model_validate(arguments)
            except ValidationError as e:
                raise ToolError(
                    "invalid_arguments",
                    f"工具{name}的参数不正确",
                    {"errors": e.errors(include_url=False)}
                ) from e

            arguments = validated.model_dump()

        try:
            result: Any = spec.handler(context=context, **arguments)

            if inspect.isawaitable(result):
                result = await result
        except ToolError:
            raise
        except TypeError as e:
            raise ToolError(
                "invalid_arguments",
                f"工具{name}的参数不正确：{e}"
            ) from e
        except Exception as e:
            raise ToolError(
                "tool_failed",
                f"工具{name}执行失败：{e}"
            ) from e

        return self._normalize(result)

    def _normalize(self, result: Any) -> dict[str, Any]:
        """
        Convert the result of a tool into a json serializable dict.
        """
        if result is None:
            return {"ok": True}

        if isinstance(result, dict):
            return result

        if isinstance(result, (list, tuple)):
            return {"items": list(result)}

        if isinstance(result, str):
            return {"text": result}

        try:
            return {"result": json.loads(json.dumps(result, ensure_ascii=False))}
        except (TypeError, ValueError):
            return {"result": str(result)}


_registry: ToolRegistry | None = None


def get_registry() -> ToolRegistry:
    """
    Return the global tool registry with the built-in tools loaded.
    """
    global _registry

    if _registry is None:
        from .data_tools import register_data_tools
        from .strategy_tools import register_strategy_tools
        from .backtest_tools import register_backtest_tools
        from .support_tools import register_support_tools

        registry: ToolRegistry = ToolRegistry()
        register_data_tools(registry)
        register_strategy_tools(registry)
        register_backtest_tools(registry)
        register_support_tools(registry)
        _registry = registry

    return _registry


def reset_registry() -> None:
    """
    Drop the cached registry, used by the tests.
    """
    global _registry

    _registry = None
