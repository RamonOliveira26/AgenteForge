# Permissões / Permissions

| Papel / Role | Ler / Read | Executar / Execute | Editar / Edit | Publicar / Publish | Aprovar / Approve | Orçamento / Budget | Gerir / Manage | Auditoria / Audit |
|---|---|---|---|---|---|---|---|---|
| Admin | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Builder | ✓ | | ✓ | ✓ | | | | |
| Operator | ✓ | ✓ | | | | | | |
| Approver | ✓ | | | | ✓ | | | |
| Auditor | ✓ | | | | | | | ✓ |
| Viewer | ✓ | | | | | | | |

Permissões de papéis se somam. Toda aprovação exige dois atores distintos.
A ausência de associação ativa nega acesso. A API verifica cada operação e o
worker revalida a permissão antes de executar. O cenário local sem OIDC usa
um operador sintético da Aurora. No perfil de identidade, o usuário viewer
pertence a Boreal e não acessa os casos da Aurora.

Roles combine by union. All approvals require different actors. Inactive
memberships grant no permissions. The API checks each operation. The worker
rechecks the initiating member before execution. The plain lab uses a synthetic
Aurora operator. The identity lab viewer belongs to Boreal and cannot access
Aurora incidents. The matrix also defines permissions for future operations.
