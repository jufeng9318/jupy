"""
MCP server exposing the tools of the AI assistant.

The server reuses the exact same registry as the web panel, so the tool
declarations, the argument validation and the error messages never drift
apart between the two frontends.

The server is bound to a single user at startup. It never offers a way to
switch the user, and the write tools only create proposals: the approval
always happens in the web panel.
"""

import sys
import json
import time
import asyncio
import argparse
from pathlib import Path
from typing import Any

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool

from ..errors import ToolError
from ..platform import get_user_ai_path, set_user_root_override
from ..session import SessionArchive, create_session
from ..tools.registry import Access, ToolContext, ToolRegistry, get_registry


SERVER_NAME: str = "vnpy-ai"
CLIENT_NAME: str = "mcp"


class AiMcpServer:
    """
    The MCP server bound to a single user.
    """

    def __init__(
        self,
        user_id: str,
        allow_write: bool = False,
        user_root: str | Path | None = None
    ) -> None:
        """
        Constructor.

        The user id is mandatory, because every tool reads and writes
        the directory of the bound user only.
        """
        if not user_id or not user_id.strip():
            raise ValueError("启动MCP服务必须指定用户编号")

        self.user_id: str = user_id.strip()
        self.allow_write: bool = allow_write

        set_user_root_override(user_root)

        self.registry: ToolRegistry = get_registry()
        self.archive: SessionArchive = create_session(
            get_user_ai_path(self.user_id),
            self.user_id,
            title="MCP 会话",
            client=CLIENT_NAME,
        )
        self.context: ToolContext = ToolContext(
            user_id=self.user_id,
            session_id=self.archive.session_id,
            client=CLIENT_NAME,
        )
        self.server: Server = Server(SERVER_NAME)
        self._register_handlers()

    def list_tools(self) -> list[Tool]:
        """
        Return the tools visible to the MCP client.
        """
        access: Access | None = None if self.allow_write else Access.READ
        specs = self.registry.list_specs(access)

        return [
            Tool(
                name=spec.name,
                description=spec.description,
                inputSchema=spec.parameters,
            )
            for spec in specs
        ]

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None
    ) -> list[TextContent]:
        """
        Execute a tool and archive the call into the MCP session.
        """
        arguments = arguments or {}
        started: float = time.time()
        result: dict[str, Any] = {}
        error: dict[str, Any] | None = None

        try:
            spec = self.registry.get(name)

            if spec.access == Access.WRITE and not self.allow_write:
                raise ToolError(
                    "forbidden",
                    f"当前MCP会话为只读模式，工具{name}需要以--allow-write启动",
                )

            result = await self.registry.invoke(name, arguments, self.context)
        except ToolError as e:
            error = e.to_dict()

        self.archive.append_tool_call({
            "tool": name,
            "arguments": arguments,
            "result": result,
            "error": error,
            "client": CLIENT_NAME,
            "duration_ms": round((time.time() - started) * 1000, 2),
        })

        payload: dict[str, Any] = {"error": error} if error else {"result": result}
        text: str = json.dumps(payload, ensure_ascii=False, default=str)
        return [TextContent(type="text", text=text)]

    def _register_handlers(self) -> None:
        """
        Register the tool handlers on the MCP server.
        """
        @self.server.list_tools()  # type: ignore[untyped-decorator]
        async def handle_list_tools() -> list[Tool]:
            return self.list_tools()

        @self.server.call_tool()  # type: ignore[untyped-decorator]
        async def handle_call_tool(
            name: str,
            arguments: dict[str, Any] | None
        ) -> list[TextContent]:
            return await self.call_tool(name, arguments)

    async def serve(self) -> None:
        """
        Serve the protocol over the standard input and output.
        """
        async with stdio_server() as (read_stream, write_stream):
            await self.server.run(
                read_stream,
                write_stream,
                self.server.create_initialization_options(),
            )


def build_server(
    user_id: str,
    allow_write: bool = False,
    user_root: str | Path | None = None
) -> AiMcpServer:
    """
    Build an MCP server bound to a single user.
    """
    return AiMcpServer(user_id=user_id, allow_write=allow_write, user_root=user_root)


def build_parser() -> argparse.ArgumentParser:
    """
    Build the command line parser of the MCP server.
    """
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        prog="vnpy-ai-mcp",
        description="VeighNa AI 助手的 MCP 服务（stdio）",
    )
    parser.add_argument(
        "--user-id",
        required=True,
        help="绑定的用户编号，MCP 侧不支持切换用户",
    )
    parser.add_argument(
        "--user-root",
        default="",
        help="用户根目录，默认使用 Web 服务的用户目录",
    )
    parser.add_argument(
        "--allow-write",
        action="store_true",
        help="暴露写工具（仅生成待确认提案，审批仍在 Web 面板完成）",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """
    Entry point of the MCP server.
    """
    parser: argparse.ArgumentParser = build_parser()
    args = parser.parse_args(argv)

    if not args.user_id or not args.user_id.strip():
        parser.error("必须通过 --user-id 指定用户编号")

    user_root: str = args.user_root.strip()
    server: AiMcpServer = build_server(
        user_id=args.user_id,
        allow_write=bool(args.allow_write),
        user_root=user_root or None,
    )

    print(
        f"MCP 服务已启动：user_id={server.user_id} "
        f"session_id={server.archive.session_id} "
        f"allow_write={server.allow_write}",
        file=sys.stderr,
    )

    asyncio.run(server.serve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
