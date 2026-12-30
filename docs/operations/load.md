# Reference load / Carga de referência

Run from the repository root with Docker Compose and [k6 v2.4.0](https://github.com/grafana/k6/releases/tag/v2.4.0). Set `AF_K6` to the executable if it is outside PATH. Windows amd64 archive SHA-256 `aaa90b3afc336faf90172c7addf45c4f41305f6f188e3d564f79466e80ac68e3`.

```sh
uv run --no-sync python scripts/check_load.py --stage pilot
uv run --no-sync python scripts/check_load.py --stage before
```

Each invocation creates a disposable random Compose project with PostgreSQL, Redis, one API, six workers and 25 different synthetic Aurora operators. The script requires an empty run table, provisions local sessions, checks the simulation provider and discovers a numeric loopback address. It accepts no destination argument. Never point this workload at a shared service. Authentication checks, CSRF, tenant scope, quotas, budget and event persistence remain active. Login time, real inference and human approvals are outside this experiment.

Use uma máquina sem outros testes em andamento. O piloto de 45 s verifica o circuito, sem qualificar desempenho. Na campanha completa os 25 usuários entram escalonados na primeira volta e permanecem ativos. Cada um envia uma investigação simples de INC-001, consulta a fila e lê a execução anterior e seu fluxo SSE até o evento final. A medição inclui transporte e validação do corpo. O tempo SSE cobre o replay completo, sem medir o primeiro byte de uma transmissão ao vivo. Cada volta começa idealmente a cada 13,5 s, sem compensar atrasos com rajadas. O perfil usa 120 s de aquecimento e 600 s estáveis. Nos últimos 30 s varia apenas o intervalo para 4,5 s, até o limite seguro de 25 usuários. Não buscar saturação fora deste projeto local.

A fase é definida pelo início da volta. O p95 e o p99 usam a posição de teto no conjunto ordenado de tentativas, inclusive erros. HTTP inesperado, corpo inválido, trabalho ainda incompleto na consulta seguinte e SSE sem encerramento contam como erros. A amostra de conclusão é identificada pelas chaves de idempotência das admissões da janela estável e pelo relógio do PostgreSQL. Os tempos de fila vão até o primeiro evento de execução. O teste compara o total de admissões com as linhas recuperadas e conta relatórios duplicados em todas as fases. O sucesso do comando indica coleta íntegra. A decisão de promoção também exige os limites abaixo.

| Stable window / Janela estável | Required / Exigido |
| --- | --- |
| Each route | ≥ 1,000 successful samples and < 1% errors |
| Read and queue p95 | ≤ 500 ms |
| Admission p95 | ≤ 800 ms |
| Completion p95 | ≤ 10,000 ms and no duplicates |

The ignored directory `.agentforge/load/<stage>-<UTC>/` contains `samples.json` (filtered attempt data), `jobs.json` (database timings), `resources.json` (Docker stats, database connections including the observer, queued jobs), `plans.json` (post-run EXPLAIN ANALYZE under forge_app with row security) and `result.json` (summary with sample hash). Snapshots are about 28 seconds apart. Their maxima can miss bursts. Raw k6 output and temporary session inputs are discarded. Keep these captures private.

## Laboratório / Lab

Intel Core i7-1255U, RAM 16 GB, Docker Engine 26.1.4, Compose 2.27.1, 12 CPUs lógicas e limite de 7,60 GiB no Docker. PostgreSQL 16.11, Redis 7.4.12, Python 3.12.16. Quatro vagas de execução por organização, limite global de quatro e fila de até 20. O primeiro piloto com duas vagas teve 9 recusas em 84 pedidos e p95 de conclusão de 33,19 s. Outros testes simultâneos impedem atribuir essa diferença somente às vagas. Com quatro vagas, o segundo piloto aceitou os 84 pedidos e teve p95 de 1,64 s. Os pilotos não entram na janela estável.

## Baseline / Antes dos ajustes · 2026-12-30 10:13:18 UTC

| Route | Attempts | Errors | p95 ms | p99 ms |
| --- | ---: | ---: | ---: | ---: |
| Queue | 1111 | 0 | 143 | 180 |
| Read | 1111 | 17 | 129 | 177 |
| Admission | 1111 | 0 | 226 | 312 |
| SSE | 1111 | 17 | 163 | 10001 |

**FAIL**. Steady read and stream error rates were each 1.53%. The next read found 17 unfinished jobs (HTTP 200) and 17 streams timed out. All 1,111 accepted jobs eventually succeeded, zero duplicate reports. Queue p95 was 1,965 ms, completion p95 2,328 ms and p99 30,884 ms. Eighteen jobs waited 30.15–60.72 s before starting. The peak admitted 75 of 129 requests with 54 HTTP 429 responses and p95 of 1,854 ms. This overload is outside the steady budget.

As 27 coletas de recursos atingiram 808,68% de CPU agregada (100% por núcleo), 772,05 MiB, 24 conexões e 16 trabalhos na fila. Na janela estável foram até nove conexões e oito na fila. O plano da capacidade com cálculo de estimativa usou 119 blocos já em cache e 2,071 ms. Só a contagem de pendências usou um bloco e 0,038 ms. A consulta de consumo levou 1,827 ms. São observações individuais após o ensaio, sem inferir ganho de latência da API. Os intervalos de 30 s coincidem com o tempo para recuperação de mensagens pendentes no Redis. O ensaio mede esta máquina e este cenário, sem inferência real nem garantia para produção.

Sample SHA-256 `3890c567eb2d41122725ed8cd45abb23abafaa8a29e9f5f1ff7aabf4f9625525`.

## Repetition / Após os ajustes · 2026-12-30 10:29:36 UTC

The measured delay matched the Redis pending timeout. When no slot is available the worker now marks the same incomplete generation for republication in PostgreSQL before acknowledging the delivery. A failed write or lost lease still leaves the hint recoverable. The request path keeps the scoped transaction, admission lock and backlog check but no longer aggregates the event history for a display estimate. The queue endpoint retains that estimate. No polling interval, resource limit, identity, dataset, pace or test code changed.

```sh
uv run --no-sync python scripts/check_load.py --stage after
uv run --no-sync python scripts/compare_load.py .agentforge/load/before-20261230T101318Z .agentforge/load/after-20261230T102935Z
```

Substitua as pastas pelos seus horários de execução. O comparador confere hash das amostras, totais, percentis e configuração das duas campanhas e aplica os limites absolutos à segunda. Confirme também a máquina e os testes de autorização, concorrência e recuperação antes de aceitar alterações.

| Stable window | Attempts | Errors | p95 before → after (ms) | p99 before → after (ms) | p95 margin (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Queue | 1111 | 0 | 143 → 112 | 180 → 138 | 388 |
| Read | 1111 | 0 | 129 → 98 | 177 → 130 | 402 |
| Admission | 1111 | 0 | 226 → 177 | 312 → 211 | 623 |
| SSE | 1111 | 0 | 163 → 106 | 10001 → 141 | — |
| Completion | 1111 | 0 | 2328 → 2683 | 30884 → 3374 | 7317 |

**PASS na janela estável**. As 1.111 execuções terminaram sem duplicação. O p95 de espera subiu de 1.965 para 2.432 ms e o p95 até a conclusão aumentou 355 ms. O p99 de conclusão caiu 27,51 s. O pico continuou saturando o serviço. Em 135 admissões, 57 foram recusadas com HTTP 429 (42,2%, antes 41,9%). Das 92 leituras, 42 encontraram trabalho incompleto. Dois fluxos expiraram e o p95 de SSE piorou de 5.910 para 9.661 ms no pico. Não dimensione o serviço para esse ritmo.

Across 28 snapshots, the highest aggregate CPU was 471.55%, memory 749.06 MiB, connections 11 and backlog 16. The full capacity plan took 1.959 ms versus 0.059 ms for the count alone. Resource peaks can fall between probes. Two runs cannot separate host variation from each change's contribution. No production capacity or model quality claim follows.

Sample SHA-256 `78032860bbbcee881c9642ee68e085b8f751769356c96d3344da8dce1315ae66`.
