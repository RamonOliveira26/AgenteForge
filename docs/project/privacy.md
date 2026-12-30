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
legal impede a purga. Os prazos acima definem a política. O descarte físico
ainda depende do trabalho de ciclo de vida. Não use dados reais no laboratório.

The server binds tenant and purpose before resolving an allowed credential
name from a restricted mount outside Git. Use a separate mount root, with
directories for tenant UUID and purpose. Rotate via atomic replacement.
Reads reopen the file each time. No value cache survives a call. Do not log
the return value or expose the mount path. Keep the directory read-only to
application processes. The local realm and environment files are separate
development-only secrets. Never ship them as application artifacts.
