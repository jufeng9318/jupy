# Build the VeighNa web service
#
# Stage 1 builds the Vue frontend, stage 2 provides the python runtime
# with the ta-lib native library and the Chinese locale.

# ----------------------------------------------------------------------
# Stage 1: frontend
# ----------------------------------------------------------------------
FROM node:20-alpine AS frontend

WORKDIR /app/web

COPY web/package.json web/package-lock.json* ./
RUN npm install

COPY web/ ./
RUN npm run build

# ----------------------------------------------------------------------
# Stage 2: runtime
# ----------------------------------------------------------------------
FROM python:3.13-slim AS runtime

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=Asia/Shanghai \
    LANG=zh_CN.UTF-8 \
    LC_ALL=zh_CN.UTF-8

# Build dependencies of ta-lib and the runtime dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        wget \
        ca-certificates \
        tzdata \
        locales \
    && ln -snf /usr/share/zoneinfo/$TZ /etc/localtime \
    && echo $TZ > /etc/timezone \
    && locale-gen zh_CN.GB18030

# Build and install the ta-lib native library
RUN wget -q https://pip.vnpy.com/colletion/ta-lib-0.6.4-src.tar.gz \
    && tar -xf ta-lib-0.6.4-src.tar.gz \
    && cd ta-lib-0.6.4 \
    && ./configure --prefix=/usr/local \
    && make -j1 \
    && make install \
    && cd / \
    && rm -rf ta-lib-0.6.4 ta-lib-0.6.4-src.tar.gz \
    && ldconfig

WORKDIR /app

COPY pyproject.toml README.md ./
COPY vnpy/ ./vnpy/

# The web service runs without the desktop user interface, so the Qt
# dependencies of the desktop extra are intentionally not installed.
RUN python -m pip install --upgrade pip wheel \
    && python -m pip install ".[alpha,web]"

# Install the frontend build output
COPY --from=frontend /app/vnpy/web/static/dist ./vnpy/web/static/dist

# Create the non root user and the runtime directories
RUN useradd --create-home --uid 1000 vnpy \
    && mkdir -p /home/vnpy/.vntrader /data/lab \
    && chown -R vnpy:vnpy /home/vnpy /data/lab

COPY docker/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

USER vnpy

VOLUME ["/home/vnpy/.vntrader", "/data/lab"]

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health')"

ENTRYPOINT ["/entrypoint.sh"]
