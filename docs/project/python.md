# Python

Use Python 3.12 e uv 0.14.0 no diretório raiz. Os pacotes usam o mesmo
uv.lock. A API e o worker não abrem conexões ao importar módulos.
Run from the repository root with Python 3.12 and uv 0.14.0. API and worker
share the lockfile and defer network access until runtime.

    uv sync --locked
    uv run --frozen ruff check apps packages scripts tests
    uv run --frozen mypy
    uv run --frozen pytest
    uv run --frozen python -m apps.api.main
    uv run --frozen python -m apps.worker.main

Sem AF_DATABASE_URL e AF_REDIS_URL, /healthz continua ativo e /readyz retorna
503. /version informa a versão de desenvolvimento. SIGINT encerra os processos.
Os perfis externos recusam o modo de demonstração e exigem Redis com TLS.
Ainda não há suporte para publicar esses perfis.

With no service URLs, liveness remains available and readiness returns 503.
The version endpoint reports the development version. SIGINT shuts down both
processes. External profiles reject demo mode and require Redis over TLS.
Deployment of those profiles is not supported yet.
