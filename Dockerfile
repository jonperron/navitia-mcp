# Stdio MCP server image. Run with `docker run -i --rm -e NAVITIA_TOKEN=... navitia-mcp`.

FROM ghcr.io/astral-sh/uv:0.13-python3.12-trixie-slim AS builder
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0

# Install dependencies before copying src/, so source edits reuse this layer.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY README.md ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

FROM python:3.12-slim-trixie
RUN useradd --system --uid 10001 --no-create-home navitia
COPY --from=builder /app/.venv /app/.venv

USER navitia
ENTRYPOINT ["/app/.venv/bin/navitia-mcp"]
