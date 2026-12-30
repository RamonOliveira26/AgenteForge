# Acompanhamento / Event streams

Na rota /api/v1/runs/{id}/stream envie Last-Event-ID com o último número
já aplicado. Descarte duplicatas pela dupla execução e sequência. Em 410,
obtenha um novo snapshot e confira o histórico disponível. Em closed, confirme
o acesso antes de tentar reconectar.

Each request and each subsequent page rechecks tenant membership. No database
connection is held while clients read SSE data. Responses include periodic
heartbeats and a recovery cursor on slow consumption. Test with two API
instances using scripts/check_baseline.py.
