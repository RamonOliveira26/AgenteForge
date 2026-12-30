# Recuperação distribuída / Distributed recovery

Use `make test-runtime` em Docker Compose. O laboratório cria uma rede local,
dois processos da API, dois workers e dados sintéticos. Consulte as medições
no recibo de verificação. A perda de um processo não apaga o estado já confirmado.

```mermaid
sequenceDiagram
participant A as API
participant D as PostgreSQL
participant R as Redis
participant W as Worker
participant B as Replacement
A->>D: Commit queued event, run and outbox
W->>R: XADD and XREADGROUP
W->>D: Acquire lease and checkpoint
Note over W: Interrupted during fan-out
B->>R: XAUTOCLAIM
B->>D: Acquire next fence and resume
B->>D: Commit report, usage, outcome and completion
B->>R: XACK
A->>D: Replay into a linked child
```

A second test boundary terminates the worker after the child result is stored
and before acknowledgement. Recovery must drain the pending delivery without
a second report or a duplicate usage entry. No external model or billing is
involved. An unknown price stays null.

## Ensaio local de 30/12/2026 UTC

O primeiro ensaio de `make test-runtime` recuperou a execução em **30,91 s**
entre a confirmação da interrupção e a observação de sucesso, incluindo a
subida dos workers. O limite desse cenário era de 120 s. A medição usa
PostgreSQL 16, Redis 7, duas APIs, dois workers e regras determinísticas.
Uma amostra local não estabelece um percentil ou uma garantia em produção.

| Momento | Observação |
| --- | --- |
| Admissão | Uma execução aceita, uma mensagem durável durante a queda do Redis |
| Interrupção dos ramos | Checkpoint persistido antes do encerramento do processo |
| Recuperação | Segundo número de posse, um relatório e um sucesso |
| Reprocessamento | Duas solicitações idempotentes devolveram a mesma filha |
| Interrupção após persistência | A entrega repetida preservou os resultados |
| Reconciliação | Duas execuções, quatro eventos ordenados em cada uma, zero posses ativas, zero itens pendentes |

Cada execução teve seis subtotais de uso estimado, com uma tentativa por
subtotal. Não havia tarifa monetária. Identificadores, cookies, credenciais
e textos dos incidentes foram omitidos.
