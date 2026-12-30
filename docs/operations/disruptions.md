# Disruptions / Falhas controladas

Run `uv run --no-sync python scripts/check_chaos.py` from the repository root on the local Docker engine. Each rehearsal gets an isolated Compose project, random loopback port, disposable PostgreSQL, Redis, synthetic identities and a simulation provider. There is no remote target flag. Never pass live service credentials. Use `AF_PROFILE=lab` or leave the variable unset.

O ensaio verifica o perfil, o endereço de loopback, o nome aleatório do projeto e a lista de serviços permitidos antes de parar um componente. Atraso de três segundos no provedor fica restrito ao processo de simulação temporário. A interrupção do Redis ocorre com trabalho gravado e worker parado. O coletor fica fora do ar durante uma execução inteira. O teste da API redescobre a porta local após o reinício.

Stop at the first failed assertion, unexpected state, undrained outbox, recovery over 120 seconds or the 540-second exercise deadline. Cleanup runs even on a keyboard interruption. Do not remove unrelated Docker resources if cleanup fails. Check the project name printed by Compose, then inspect only its containers, networks and volumes. The rehearsal injects a KeyboardInterrupt while the worker is stopped and checks that the worker is running again before teardown.

A duração vai do início da restauração à confirmação do estado final, incluindo inicialização e consulta. Para telemetria e provedor lento, mede a conclusão durante a falha. A prova exige exatamente um relatório e duas linhas de consumo por execução, cinco sucessos no total, nenhuma pendência de entrega e nenhuma ação de ticket. Recibo privado em `.agentforge/evidence/078/recovery.json`.

## 2026-12-30 · Local simulation

| Fault | Seconds until verified |
| --- | ---: |
| Worker restart | 12.281 |
| Redis and worker restart | 16.421 |
| API restart | 14.109 |
| Collector unavailable | 3.375 |
| Slow simulation | 12.531 |

All five jobs finished with one report each. The outbox drained after every case. The cancellation exercise restored the worker before the final teardown. No ticket was requested. Each duration is a single observation on the reference laptop.
