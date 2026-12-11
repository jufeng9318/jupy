#!/bin/sh
# Entry point of the VeighNa web service.
set -e

# The workers must stay at one, because the trading platform keeps its
# state in process level singletons.
exec uvicorn vnpy.web.server:app \
    --host "${VNPY_WEB_HOST:-0.0.0.0}" \
    --port "${VNPY_WEB_PORT:-8000}" \
    --workers 1 \
    --proxy-headers \
    --forwarded-allow-ips '*'
