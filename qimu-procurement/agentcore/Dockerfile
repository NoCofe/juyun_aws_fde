# syntax=docker/dockerfile:1
# Build using --platform linux/arm64 for AgentCore Runtime.
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.9.18 /uv /usr/local/bin/uv
WORKDIR /opt/qimu
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev
COPY runtime.py ./
RUN useradd --system --uid 10001 qimu
USER 10001
EXPOSE 8080
CMD ["/opt/qimu/.venv/bin/uvicorn", "runtime:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
