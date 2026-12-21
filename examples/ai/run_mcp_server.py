"""
Start the MCP server of the AI assistant over stdio.

Usage:

    python examples/ai/run_mcp_server.py --user-id <user_id> [--user-root <dir>] [--allow-write]

Required environment variables:

    None for read only tools. The write tools only generate proposals, so
    the approval always happens in the web panel. Set VNPY_WEB_ROOT when
    the web service stores its data outside the default directory, or
    pass --user-root explicitly.
"""

import sys


USAGE: str = (
    "用法：python examples/ai/run_mcp_server.py "
    "--user-id <用户编号> [--user-root <用户根目录>] [--allow-write]\n"
    "依赖：pip install -e \".[ai]\"（需要 mcp>=1.0.0,<2.0.0）\n"
    "环境变量：VNPY_WEB_ROOT 可指定 Web 服务的数据根目录，或使用 --user-root；\n"
    "写工具仅生成待确认提案，审批请在 Web 面板的 AI 助手中完成。\n"
)


def main() -> int:
    """
    Print the usage and start the MCP server.
    """
    if any(arg in {"-h", "--help"} for arg in sys.argv[1:]):
        print(USAGE)
        return 0

    try:
        from vnpy.ai.mcp.server import main as run_server
    except ImportError as e:
        print(f"无法导入 MCP 依赖：{e}\n{USAGE}", file=sys.stderr)
        return 1

    if len(sys.argv) <= 1:
        print(USAGE, file=sys.stderr)

    return run_server(sys.argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
