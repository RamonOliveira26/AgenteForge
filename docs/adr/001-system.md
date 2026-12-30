# 001 · Fronteiras e falhas / Boundaries and failures

Decisão aceita para a v1. Este é o desenho alvo. Veja o [escopo](../project/scope.md)
e o [registro de execução](../project/tracking.md) para separar desenho e entregas.
Accepted design for v1. The ledger tracks actual implementation.

## Propriedade / Ownership

- Um monorepo com [uv](https://docs.astral.sh/uv/concepts/projects/workspaces/) e pnpm
  permite alterar contrato e cliente juntos. O custo é coordenar versões.
  The monorepo keeps the API and generated client aligned at the cost of shared upgrades.
- O console mantém seleção e cursor. A API valida identidade, associação ativa e
  permissão a cada pedido. O núcleo decide transições. O navegador não define papéis.
  The web client owns selection and cursor. API checks identity, active membership
  and authorization. Core owns state transitions.
- Storage grava versões, reservas, aprovações, efeitos, eventos e outbox na mesma
  transação da mudança correspondente. [RLS](https://www.postgresql.org/docs/16/ddl-rowsecurity.html)
  usa organização local à transação e papel sem privilégios de proprietário.
  PostgreSQL owns durable state. Transaction-local tenant context and a restricted
  runtime role limit the impact of a missing application filter.
- O relay envia referências via [Redis Streams](https://redis.io/docs/latest/develop/data-types/streams/).
  Perda da fila exige republicar trabalho elegível. O worker confirma após persistir,
  confere lease e versão e deduplica o efeito. Queue loss requires replay from the
  database. Workers fence stale leases, deduplicate effects and acknowledge after commit.
- [LangGraph](https://docs.langchain.com/oss/python/langgraph/persistence) coordena os nós.
  Checkpoints usam organização e execução. Repetir cria uma filha. Retomar preserva
  o ID. Models registra uso por tentativa. Tools valida escopo, aprovação e digest
  antes de chamar o simulador. Graph checkpoints belong to one tenant and run.
  Replay creates a child. Resume keeps the ID. Model adapters account per attempt.
  Tools check scope, approval and digest before invoking the simulator.

## Fluxo / Flow

```mermaid
sequenceDiagram
    participant Web
    participant API
    participant PostgreSQL
    participant Relay
    participant Redis
    participant Worker
    Web->>API: POST run + key
    API->>PostgreSQL: membership, reserve, run, event, outbox
    API-->>Web: 202 + Location
    Relay->>PostgreSQL: claim outbox
    Relay->>Redis: publish reference
    Redis->>Worker: deliver
    Worker->>PostgreSQL: lease, checkpoint, usage, event
    Worker-->>Redis: ACK
    Web->>API: stream after cursor
    API->>PostgreSQL: authorized history
    API-->>Web: SSE
```

```mermaid
flowchart LR
    Browser --> Auth
    Auth --> Membership
    Membership -->|Aurora| A
    Membership -->|Boreal| B
    Membership -->|missing| Deny
    subgraph Aurora
        A[RLS Aurora] --> AC[Checkpoints Aurora]
    end
    subgraph Boreal
        B[RLS Boreal] --> BC[Checkpoints Boreal]
    end
```

## Ciclo / Lifecycle

Cada aresta requer versão esperada e auditoria atômica. Falha de autorização
bloqueia o efeito. Sem inferência autorizada, a execução falha ou aguarda nova
tentativa dentro do orçamento.
Every edge requires an expected version and atomic audit. Denied authorization
prevents effects. Unavailable inference can retry only within budget.

```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> running
    queued --> cancelled
    queued --> expired
    running --> waiting_approval
    running --> retry_wait
    running --> succeeded
    running --> failed
    running --> cancelled
    running --> expired
    waiting_approval --> queued
    waiting_approval --> cancelled
    waiting_approval --> expired
    retry_wait --> queued
    retry_wait --> failed
    retry_wait --> cancelled
    retry_wait --> expired
    succeeded --> [*]
    failed --> [*]
    cancelled --> [*]
    expired --> [*]
```

## Provas previstas / Planned verification

[Controles críticos e riscos residuais / Threat model](../project/risk.md)

| Uso / Use | Dono / Owner | Risco / Risk | Teste / Test | Evidência / Evidence |
|---|---|---|---|---|
| Entrar / Sign in | API | Sessão revogada / Revoked session | Trocar organização / Switch tenant | 403, audit |
| Administrar / Administer | API | Escalada / Escalation | Remover último admin / Remove last admin | Conflict |
| Publicar / Publish | Core | Mutação / Mutation | Editar versão / Edit version | Digest |
| Iniciar / Start | Storage | Duplicação / Duplicate | Repetir chave / Repeat key | Run ID |
| Investigar / Investigate | Worker | Fonte falsa / False source | Retirar log / Remove log | Abstenção / Abstention |
| Acompanhar / Follow | API | Lacuna / Gap | Reconectar / Reconnect | Event IDs |
| Retomar / Resume | Worker | Lease antigo / Stale lease | Derrubar worker / Kill worker | Checkpoint |
| Cancelar / Cancel | Core | Corrida / Race | Concluir em paralelo / Compete with finish | State version |
| Aprovar / Approve | Tools | Autoaprovação / Self-approval | Mesmo ator / Same actor | Denial |
| Simular / Simulate | Tools | Efeito duplo / Double effect | Reentrega / Redelivery | Ticket ID |
| Medir / Account | Models | Excesso / Overspend | Reservas concorrentes / Race reservations | Ledger |
| Comparar / Compare | Evals | Vazamento / Leakage | Separar gabarito / Hold out answers | Dataset hash |
| Exportar / Export | API | Segredo / Secret | Marcador sintético / Canary | Redacted report |
| Auditar / Audit | Storage | Acesso cruzado / Cross-read | Boreal lê Aurora / Boreal reads Aurora | 404 |
| Restaurar / Restore | Ops | Perda / Loss | Recuperar cópia / Recover copy | RTO, RPO |
