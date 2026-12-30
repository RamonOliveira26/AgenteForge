# Auditoria / Audit

O perfil OIDC exige Admin ou Auditor para GET /api/v1/audit. O parâmetro
limit aceita de 1 a 100 itens. Use next_cursor como cursor da página seguinte.
O banco registra alterações de associação e transições de execução por gatilhos
dentro da transação original. A aplicação não tem acesso direto de escrita na
tabela de auditoria. Um rollback também desfaz o evento.

GET /api/v1/audit/export returns an allowlisted JSON page with only the action,
result, reason code, UTC timestamp and version. The full view includes local
actor, organization, target and correlation identifiers. Request bodies, tokens,
session identifiers and model prompts are excluded. This ledger covers committed
changes. Rejected requests need separate operational monitoring.
