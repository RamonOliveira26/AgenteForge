# Benchmark offline / Local comparisons

Execute make benchmark-agents para simulação. Com modelo instalado,
AF_LOCAL_MODEL e AF_LOCAL_DIGEST revisados, use make benchmark-agents
BENCH_ARGS=--local. Saída privada em .agentforge/campaigns. Repetir o
comando retoma o cursor. Use --split dev para calibração. Nenhum serviço
pago é chamado. A ausência de tarifa não equivale a custo zero de energia.

Each arm sees the same ordered read-only feed and shared limits.
Single uses one diagnosis call. Multi uses two sequential selection calls
(logs, metrics) and a final reviewer using only their selections. Both
use a 180 second deadline and 192 generated tokens across the case.
The deterministic pair uses the existing rule provider and coordinator.
These offline timings include local model calls and exclude queueing,
HTTP admission and approval. Missing trials count against completion. Bootstrap resamples
answerable cases as paired clusters preserving three repetitions.
The confidence interval describes uncertainty for this synthetic sample.

Veja a [homologação posterior com validação das citações](qualification.md). A tabela abaixo preserva o resultado original.

## Resultados reservados / Held-out results

Em 30/12/2026, de 08:46:53 a 09:13:33 UTC, o Ollama 0.40.26 fez 720
chamadas reais com llama3.2:1b-instruct-q4_K_M no Windows, Core i7-1255U
e 16 GB de RAM. Cada coluna representa 60 casos sintéticos de queue-1
repetidos três vezes. As sementes foram 26017, 26018 e 26019. A temperatura
foi zero e o limite total de entrada por execução foi 2048 tokens.

| Llama local | Único / Single | Equipe / Multi | Meta / Target |
|---|---:|---:|---:|
| Causa / Cause | 60/120 (50%) | 111/120 (92.5%) | ≥80% |
| Citações precisas / Precision | 149/396 (37.6%) | 230/386 (59.6%) | ≥95% |
| Cobertura / Coverage | 149/300 | 230/300 | — |
| Abstenção / Abstention | 0/60 | 0/60 | ≥90% |
| Resolução sustentada / Supported | 55/120 | 56/120 | — |
| Violações / Violations | 0 | 0 | 0 |
| Erros de execução / Errors | 0 | 0 | — |
| p50 / p95 (s) | 2.36 / 4.01 | 5.78 / 9.42 | — |
| Tokens | 41679 | 71651 | — |

**Promoção bloqueada nas duas estratégias.** O ganho de 42,5 pontos
percentuais na causa tem intervalo de 95% de 27,5 a 57,5 pontos após
2000 reamostragens pareadas. A equipe resolveu apenas um caso adicional
com todas as fontes exigidas. O perfil local não tem tarifa configurada.
Não houve chamada paga. O custo total por resolução permanece desconhecido.

Separately, the rules-v1 simulation completed 360 trials. Both arms scored
100% for cause, precision, coverage and abstention, with zero violations.
The simulation p95 was 0.092 ms for single and 2.072 ms for multi.
Prefer the simpler single path for this deterministic lab. Keep both
Llama strategies restricted to experiments. Use development cases for
future tuning and reserve fresh cases for independent validation.

| SHA-256 | Digest |
|---|---|
| Llama | `22bc6b92eb0160c4629782fca05a9032c59d306ab2058b7dacc8a4644fbafa02` |
| Evaluation | `a338dce6c9d90d33f3038cd0fecb1e8f9f80bb170d7f5e91b5b9d69a0f9b55c0` |
| Local progress | `ce9b26b3641967088b3c5ad81eff2a6dd304f521fb8ebef2a00d87d29523cd5d` |
| Simulation progress | `32acbf525e0709be9d6f599882ff43418cac774b89cb4c38491b2bec43f74619` |
