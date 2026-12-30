FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv
FROM python:3.12.16-alpine@sha256:3ed2b2d6f92e4b4fce1ae0ea0e6759f05799626387ec288962e947565ab7d3dc AS runtime-base
RUN apk add --no-cache busybox=1.38.0-r13 busybox-binsh=1.38.0-r13 ssl_client=1.38.0-r13 krb5-libs=1.22.5-r0 sqlite-libs=3.54.1-r2
RUN python -m pip uninstall -y pip
FROM runtime-base AS builder
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /srv
COPY uv.lock pyproject.toml ./
COPY apps/api/pyproject.toml apps/api/
COPY apps/worker/pyproject.toml apps/worker/
COPY packages/core/pyproject.toml packages/core/
RUN uv sync --frozen --no-dev --no-install-workspace --no-cache
FROM runtime-base
WORKDIR /srv
COPY --from=builder /srv/.venv /srv/.venv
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
