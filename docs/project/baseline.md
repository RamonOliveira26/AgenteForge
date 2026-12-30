# Investigador de referência / Single agent

O bootstrap do laboratório publica uma revisão no catálogo e fixa o ID no fluxo
de referência. O worker valida o digest, renderiza as fontes, reserva tokens e
registra a tentativa. O relatório exige diagnóstico, fontes, confiança descritiva,
limitações e próxima ação. O perfil padrão é simulação. Execute python scripts/check_baseline.py
para reproduzir os três incidentes pela API.

For local inference evaluation only, set the worker's AF_INFERENCE to ollama and
configure AF_LOCAL_MODEL, AF_LOCAL_DIGEST and AF_OLLAMA_ENDPOINT as documented
in [Ollama](ollama.md). Use an isolated server reachable as ollama on port 11434
in the internal network or a loopback server for a native worker. No cloud or
paid provider is used. Invalid or incomplete replies fail the run. The deterministic
test cannot certify the real profile. The present lab worker only accepts single
investigations. Graph support follows separately.

The lab probe checks a heartbeat on private tmpfs every five seconds.
The worker refreshes it only after checking PostgreSQL and Redis and finishing
its current tick. Missing markers and markers older than 30 seconds fail the
probe. Slow inference can make the lab worker temporarily unhealthy. The probe
does not terminate a running generation.

## Prova local / Local smoke

O teste de geração do INC-001 levou 47,688 s com Ollama 0.40.26 e
`qwen2.5:0.5b` em Windows com 16 GiB de memória instalada. O cliente recebeu
um objeto JSON não vazio e o encerramento normal do modelo. A medição inclui
a consulta de capacidades. É uma amostra única, sem avaliação de precisão.

To reproduce, use the [local setup](ollama.md) with the following reviewed
manifest digest, then run `uv run python -m scripts.check_ollama`.
No weights or credentials are included in this repository.

```text
a8b0c51577010a279d933d14c2a8ab4b268079d44c5c8830c0a93900f1827c67
```
