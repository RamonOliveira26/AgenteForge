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
COPY apps/api apps/api
COPY apps/worker apps/worker
COPY packages packages
RUN mkdir -p /release/packages/storage && cp -R packages/core packages/models packages/tools /release/packages/ && cp packages/storage/*.py /release/packages/storage/ && rm /release/packages/storage/env.py /release/packages/storage/bootstrap.py

FROM runtime-base AS python-app
WORKDIR /srv
COPY --from=builder /srv/.venv /srv/.venv
ENV PATH="/srv/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ARG REVISION
ARG VERSION
LABEL org.opencontainers.image.revision=$REVISION \
      org.opencontainers.image.version=$VERSION \
      org.opencontainers.image.source="https://github.com/RamonOliveira26/AgenteForge"
ENV AF_BUILD_REVISION=$REVISION AF_BUILD_VERSION=$VERSION
USER 65532:65532
STOPSIGNAL SIGTERM

FROM python-app AS api
COPY --from=builder /release/packages packages
COPY apps/api/*.py apps/api/
COPY apps/worker/specialists.py apps/worker/
EXPOSE 8100
HEALTHCHECK --interval=10s --timeout=5s CMD ["python","-c","import urllib.request as u; u.urlopen('http://127.0.0.1:8100/readyz', timeout=4)"]
CMD ["uvicorn","apps.api.main:create_app","--factory","--host","0.0.0.0","--port","8100","--no-access-log","--timeout-graceful-shutdown","25"]

FROM python-app AS worker
COPY --from=builder /release/packages packages
COPY apps/api/*.py apps/api/
COPY apps/worker/*.py apps/worker/
ENV AF_LAB_HEARTBEAT=1
HEALTHCHECK --interval=10s --timeout=5s CMD ["python","-m","apps.worker.main","--health"]
CMD ["python","-m","apps.worker.main"]

FROM python-app AS migrate
COPY packages packages
COPY apps/api/*.py apps/api/
COPY apps/worker/specialists.py apps/worker/
COPY alembic.ini .
CMD ["python","-m","packages.storage.bootstrap"]
