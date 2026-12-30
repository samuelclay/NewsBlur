# syntax=docker/dockerfile:1.7
# docker/newsblur_base_image.Dockerfile: Multi-stage Python 3.13 image for NewsBlur web and Celery workers.

FROM ghcr.io/astral-sh/uv:0.9.30 AS uv_bin

# --- Builder stage: install dependencies into /venv ---
FROM python:3.13-slim-bookworm AS builder

WORKDIR /srv/newsblur

# Only gcc + libpq-dev are needed at build time (psycopg2 compiles against libpq;
# all other native dependencies including tiktoken, numpy, scipy, lxml, cryptography,
# gevent, and lightningcss install from prebuilt cp313 manylinux wheels).
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    apt-get update \
    && apt-get install -y --no-install-recommends \
        gcc \
        libc6-dev \
        libpq-dev

COPY --from=uv_bin /uv /uvx /usr/local/bin/

ENV UV_PROJECT_ENVIRONMENT=/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

COPY pyproject.toml uv.lock /srv/newsblur/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-install-project

# --- Runtime stage: minimal libraries + compiled /venv ---
FROM python:3.13-slim-bookworm AS runtime

WORKDIR /srv/newsblur
ENV PYTHONPATH=/srv/newsblur \
    VIRTUAL_ENV=/venv \
    UV_PROJECT_ENVIRONMENT=/venv \
    PATH="/venv/bin:${PATH}"

RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
        libjpeg62-turbo \
        libpq5 \
        libxslt1.1 \
    && printf 'export PATH="/venv/bin:$PATH"\n' > /etc/profile.d/venv.sh

COPY --from=uv_bin /uv /usr/local/bin/uv
COPY --from=builder /venv /venv
