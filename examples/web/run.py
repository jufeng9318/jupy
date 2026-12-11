"""
Launch the VeighNa web service.

Run with::

    python examples/web/run.py

The service listens on http://127.0.0.1:8000 by default, and the
interactive documentation is available at /docs.
"""

import os
import sys
from pathlib import Path

# Make sure the local vnpy package is importable
sys.path.insert(0, str(Path(__file__).parent.parent.parent))


def main() -> int:
    """
    Start the web service.
    """
    import uvicorn

    host: str = os.environ.get("VNPY_WEB_HOST", "127.0.0.1")
    port: int = int(os.environ.get("VNPY_WEB_PORT", "8000"))

    print(f"VeighNa Web 服务启动中，请访问 http://{host}:{port}")

    uvicorn.run(
        "vnpy.web.server:app",
        host=host,
        port=port,
        workers=1,
        reload=False
    )

    return 0


if __name__ == "__main__":
    sys.exit(main())
