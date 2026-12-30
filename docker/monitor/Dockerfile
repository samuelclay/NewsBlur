# syntax=docker/dockerfile:1.7
# docker/monitor/Dockerfile: Multi-stage Python 3.13 image for NewsBlur Flask DB health monitor.

FROM ghcr.io/astral-sh/uv:0.9.30 AS uv_bin

# --- Builder stage ---
FROM python:3.13-slim-bookworm AS builder

WORKDIR /srv/newsblur

RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    apt-get update \
    && apt-get install -y --no-install-recommends \
        gcc \
        libc6-dev \
        libpq-dev

COPY --from=uv_bin /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

RUN uv venv /venv
COPY flask_monitor/requirements.txt /srv/newsblur/requirements.txt
RUN --mount=type=cache,target=/root/.cache/uv \
    uv pip install --python /venv/bin/python -r requirements.txt

# --- Runtime stage ---
FROM python:3.13-slim-bookworm AS runtime

WORKDIR /srv/newsblur
ENV PYTHONPATH=/srv/newsblur \
    VIRTUAL_ENV=/venv \
    PATH="/venv/bin:${PATH}"

RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
        libpq5 \
    && printf 'export PATH="/venv/bin:$PATH"\n' > /etc/profile.d/venv.sh

COPY --from=builder /venv /venv
