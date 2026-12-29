# PostgreSQL no laboratório / Lab storage

`make up` aplica a migração local e carrega dados sintéticos. Repetir o seed
preserva IDs e eventos. O serviço expõe essas rotas somente quando AF_PROFILE=lab
e AF_LOCAL_DEMO=true. Mantenha a API em loopback até configurar autenticação.
Para verificar persistência execute `uv run python scripts/check_storage.py`.

`make up` migrates the lab and seeds synthetic data once. The seed preserves
existing IDs and events. Keep this unauthenticated profile on loopback.
The storage check starts its own project, runs migration once and seeds twice, admits a run and verifies it after an API restart.

1. GET /api/v1/lab fornece os IDs reais / returns actual IDs.
2. GET /api/v1/incidents/INC-001 retorna o caso / reads a case.
3. POST /api/v1/runs recebe workflow_version_id, incident_id e strategy.
   Include a unique Idempotency-Key per request. Reuse it for retries.
4. GET no endereço Location da resposta 202 / follow the 202 Location header.
