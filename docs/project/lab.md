# Laboratório isolado / Isolated lab

Pré-requisitos / Requirements: Docker Compose v2, Python 3.12, uv e GNU Make.
Use uma sessão local com Docker Desktop integrado ao WSL2 e execute na raiz.
Use a local Docker context from the repository root. Keep lab settings off servers.

| GNU Make | PowerShell no Windows / Windows PowerShell |
|---|---|
| make setup | py -3.12 scripts/quality.py setup |
| make up | py -3.12 scripts/lab.py up |
| make logs | py -3.12 scripts/lab.py logs |
| make down | py -3.12 scripts/lab.py down |
| make doctor | py -3.12 scripts/af doctor |

No WSL2, use Python 3.12 e make ou passe PYTHON=python3.12.
O setup preserva .agentforge/lab.env. Banco e fila são acessíveis apenas
na rede interna. Consulte http://127.0.0.1:8100/readyz e /version.
Down preserva os volumes. Guarde o arquivo privado enquanto usar esses volumes.
Para testar do zero, rode uv run --frozen python scripts/check_lab.py.

Under WSL2, select Python 3.12 with PYTHON=python3.12 when necessary.
Setup keeps existing private credentials. The API and Keycloak bind to loopback.
Down preserves volumes. Retain lab.env for as long as the data is needed.
The explicit lab check creates a random project and removes only its own volumes.
It checks fresh setup, readiness, dependency restarts and persistence across down.
The lab image is intended for development only.
