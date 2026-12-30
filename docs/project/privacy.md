# Dados e retenção / Data inventory

| Dado / Data | Classe / Class | Limite inicial / Initial policy | Acesso / Access |
|---|---|---|---|
| Incidentes sintéticos / Synthetic incidents | Laboratório / Lab | Vida do laboratório / Lab lifetime | Organização / Tenant |
| Execuções e eventos / Runs and events | Interno / Internal | 30 dias após conclusão / 30 days after completion | Organização / Tenant |
| Auditoria / Audit | Restrito / Restricted | 365 dias / days | Admin, Auditor |
| Sessão e tentativa de login / Session and login attempt | Restrito / Restricted | 30 min, 5 min | API |
| Convites / Invitations | Restrito / Restricted | Até 24 h / Up to 24 h | Destinatário / Invitee |
| Resposta idempotente / Mutation receipt | Interno / Internal | 24 h | Ator e organização / Actor and tenant |
| Chave de provedor / Provider credential | Secreto / Secret | Até rotação / Until rotation | Capacidade vinculada / Bound capability |

A política de cada organização fica em retention_policies. Uma retenção
legal impede a purga. Os prazos acima definem a política.

O job de manutenção usa packages.storage.retention.batch, com conexão
privilegiada exclusiva, tenant e identidade de administrador autenticada
pelo operador. Prévia por padrão. Use apply=True somente após aprovar o
lote. A autorização e a retenção legal são verificadas a cada transação.
Use o relógio do banco em operação. O argumento at serve ao ensaio isolado.
Remova somente execuções terminais após o prazo e a última atividade.
Reservas pendentes impedem a remoção. Auditoria permitida tem prazo próprio.

After commit, call sweep on a dedicated private object root with a UUID
directory per tenant. Register each immutable file, copy, cache or index
in retained_objects and bind all references in retained_refs. Shared
objects must contain only common content. Use one object per private
payload. New references to expired objects are refused after marking.
Repeat batches and sweeps to drain a backlog. Retry failures with the same
root. Never grant these tables to API or workers. Keep deletion_log across
restores, replay erase before opening reads, and rebuild indexes from live
rows. The simulator preserves opaque deduplication receipts for its lab
lifetime. Redis streams contain delivery identifiers only. Expired mutation
receipts are pruned separately. Downloads outside this root require the
recipient's own disposal policy. Full database backups require separate
rotation and replay at recovery. Use only synthetic data in this lab.

The server binds tenant and purpose before resolving an allowed credential
name from a restricted mount outside Git. Use a separate mount root, with
directories for tenant UUID and purpose. Rotate via atomic replacement.
Reads reopen the file each time. No value cache survives a call. Do not log
the return value or expose the mount path. Keep the directory read-only to
application processes. The local realm and environment files are separate
development-only secrets. Never ship them as application artifacts.
