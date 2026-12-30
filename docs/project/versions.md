# Revisões / Revisions

POST /api/v1/agents/{id}/versions exige permissão de publicação e um rascunho ativo.
Envie expected_revision, prompt_id, model, temperature e policy. O esquema precisa
aceitar os parâmetros tipados do prompt. O digest SHA-256 cobre o JSON canônico
do conteúdo, inclusive ferramentas, limites e configuração do modelo lógico.

One publication per draft revision is allowed. PUT /api/v1/agents/{id}/active
accepts version_id to roll back the alias. Resolve it before starting a run
and retain the immutable version in run_agents. POST to the version's /disable
endpoint with a reason to deny reuse. This block survives alias changes.
GET /api/v1/prompts/{id}/usage returns the first 100 published version IDs.

Run scripts/check_members.py against a disposable lab to verify concurrency,
isolation, historical reads and deactivation.
