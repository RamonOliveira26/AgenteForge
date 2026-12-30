# Reservas / Spending limits

A janela diária começa à meia-noite UTC. O laboratório começa com teto financeiro
zero e limite diário de um milhão de tokens por organização. A função de aplicação
não altera os tetos. O administrador do banco define limites para a organização,
cada agente e cada execução na mesma moeda. Uma geração paga sem preço é recusada.

Reserve the worst allowed input and output under the tenant transaction lock.
Commit the reservation before dispatch. Mark it sent before I/O. Use separate
attempt IDs for retries. Cancel unsubmitted work and reconcile expired holds.
An uncertain charge keeps the original reservation pending across windows until
confirmed. Send measured usage to settle. The ledger must retain actual overruns.

Run python scripts/check_members.py to race eight transactions against two slots
and exercise a missing price, cancellation, expiration and delayed usage.
