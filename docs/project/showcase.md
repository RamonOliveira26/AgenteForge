# Fluxo de triagem / Triage workflow

Como administrador, chame POST /api/v1/showcase na sessão do laboratório.
A resposta inclui a versão a usar em POST /api/v1/runs. A transação publica
a configuração de examples/incidents/workflow.json uma vez por organização.
Solicite request_ticket apenas quando desejar revisão humana para a ação.

Single and multi runs use the same four pinned readers. Revoked capabilities
stop the investigation. A finding of insufficient evidence ends without a
ticket. Only the local simulator receives approved operations. Run
python scripts/check_approval.py to exercise the three cases and both strategies.
