# Agentes / Agents

Crie rascunhos com POST /api/v1/agents. O proprietário vem da sessão.
O nome é único na organização mesmo após arquivamento. Os esquemas de objeto
aceitam propriedades simples declaradas e uma lista de campos obrigatórios.
As ferramentas declaradas limitam a seleção futura. Elas não concedem acesso.

GET /api/v1/agents accepts q, archived, cursor and limit. Pass archived=true
to include inactive agents. Use PUT with draft and expected_revision.
DELETE accepts expected_revision and archives the row. Historical lookups
by ID remain possible. A stale edit returns 409.

Run python scripts/check_members.py to exercise concurrent edits and tenant isolation.
