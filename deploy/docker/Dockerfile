# syntax=docker/dockerfile:1.7
FROM ghcr.io/astral-sh/uv:0.8.8 AS uv
FROM python:3.12.11-slim-bookworm AS builder
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock ./
COPY apps ./apps
COPY packages ./packages
COPY workers ./workers
RUN uv sync --frozen --all-packages --no-dev

FROM python:3.12.11-slim-bookworm AS runtime
RUN apt-get update \
    && apt-get install --yes --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 burbot \
    && useradd --system --uid 10001 --gid burbot --home-dir /app burbot
WORKDIR /app
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY --from=builder --chown=burbot:burbot /app/.venv /app/.venv
COPY --from=builder --chown=burbot:burbot /app/apps /app/apps
COPY --from=builder --chown=burbot:burbot /app/packages /app/packages
COPY --from=builder --chown=burbot:burbot /app/workers /app/workers
COPY --chown=burbot:burbot alembic.ini ./
COPY --chown=burbot:burbot migrations ./migrations
COPY --chown=burbot:burbot scripts/container-entrypoint.sh /usr/local/bin/burbot-entrypoint
USER 10001:10001
ENTRYPOINT ["/usr/local/bin/burbot-entrypoint"]
CMD ["api"]
