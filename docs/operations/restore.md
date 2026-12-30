# Restauração em isolamento / Recovery drill

Execute `uv run --no-sync python scripts/check_recovery.py` com Docker
local após o setup. O comando cria dois projetos aleatórios com credenciais
distintas. A origem contém apenas casos sintéticos. A restauração usa redes
internas sem portas publicadas. O teste exige banco vazio no segundo projeto.

| Medida no laboratório em 30/12/2026 | Observado | Limite |
|---|---:|---:|
| RTO da leitura da cópia até a reconciliação | 50,69 s | 1800 s |
| RPO entre o marcador restaurado e o último instante da origem | 10,64 s | 900 s |
| Tickets confirmados após recuperação | 1 | 1 |

A aprovação pendente permaneceu em espera. O trabalho enfileirado concluiu
somente no destino. O ensaio conferiu o identificador do ticket, o saldo
de relatórios, a revogação posterior e a exclusão posterior à cópia.
O hash da cópia cifrada fica em .agentforge/evidence/075/restore.json.
As medições descrevem esta amostra pequena. A infraestrutura externa
requer medição própria.

## Recovery sequence

1. Quiesce all writers, including workers, before the consistency marker.
   Take a custom-format PostgreSQL dump without login attempts or session data.
   Snapshot the ticket store through SQLite backup while writes remain paused.
   Never copy Redis credentials or process environments. Include all live
   object stores in the freeze if extending this lab.
2. Capture a trusted access and deletion journal up to the recovery boundary.
   The drill obtains the latest journal from its still available source.
   An online service needs an independently durable journal. Refuse to reopen
   if revocations cannot be reconciled.
3. Seal all parts with authenticated encryption and keep the key separately.
   This small exercise uses a temporary key and discards its entire test set
   on exit. For retained sets, use the protected backup target and key manager.
   Preview rotate with the approved tenant policy before expiring any objects.
   Respect holds. This implementation handles memory-sized synthetic bundles.
4. Verify authenticity, source and isolated destination before restoring.
   Review the [PostgreSQL restore trust requirements](https://www.postgresql.org/docs/16/app-pgrestore.html).
   Use a new database role secret and empty queue. Remove stale sessions and
   invitations. Intersect roles with current entitlements, replay tombstones
   and republish only unfinished outbox work.
5. Compare markers, approvals, identities and effects before routing traffic.
   Keep the original database intact. A failed recovery stays isolated.
