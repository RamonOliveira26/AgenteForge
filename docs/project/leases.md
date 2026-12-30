# Posse de trabalho / Leases

Cada aquisição vence em 30 segundos e recebe um número de posse crescente.
O worker renova a cada dez segundos e confere a posse antes de confirmar a
transação. Um worker suspenso perde a capacidade de confirmar alterações.
Uma quinta falha encerra o trabalho e registra o motivo. O PostgreSQL também
confere a posse nos três conjuntos de dados do checkpoint antes de escrever.

Redis pending entries are reclaimed with XAUTOCLAIM. PostgreSQL owns the
authoritative lease and fencing token. SIGTERM stops new polls and lets the
current transaction finish. A wait for approval is outside the runnable set.
Use scripts/check_members.py for a short real-time expiry experiment.
