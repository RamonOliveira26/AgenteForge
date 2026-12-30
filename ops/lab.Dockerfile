FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv
FROM python:3.12.14-slim-trixie@sha256:f77ac9e44ae96ef2c90b8053ea08c31f8be030f824196b0ae4db6d462c84e51f
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /srv
COPY uv.lock pyproject.toml ./
COPY apps/api/pyproject.toml apps/api/
COPY apps/worker/pyproject.toml apps/worker/
COPY packages/core/pyproject.toml packages/core/
RUN uv sync --frozen --no-dev --no-install-workspace --no-cache
ENV PATH="/srv/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY apps/api apps/api
COPY apps/readers apps/readers
COPY apps/tickets apps/tickets
RUN mkdir -p /tickets && chown 65532:65532 /tickets
COPY apps/worker apps/worker
COPY packages packages
COPY alembic.ini ./
COPY examples/incidents examples/incidents
COPY examples/results examples/results
USER 65532:65532
