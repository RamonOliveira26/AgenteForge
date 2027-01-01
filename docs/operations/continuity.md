# Continuidade com a fila indisponível

Em 01/01/2027, o ensaio local restaurou uma cópia protegida em outro projeto Docker, com redes internas e um Redis vazio. O operador não precisa fornecer credenciais de staging. Após `make setup`, use `uv run --no-sync python scripts/check_recovery.py`. O teste cria e encerra apenas o laboratório temporário. Confira o procedimento de [restauração](restore.md) antes de investigar um erro.

| Medida | Resultado | Interpretação |
| --- | ---: | --- |
| RPO observado | 18,51 s | Distância entre o marcador do banco na cópia e o último horário da origem. Meta de até 900 s. |
| RTO observado | 66,64 s | Da abertura do pacote até a validação da réplica, dos efeitos e da métrica do worker. Meta de até 1.800 s. |
| Maior espera inicial | 66,41 s | Máximo entre a criação e o primeiro evento de execução ou cancelamento nos quatro casos acompanhados. |

Uma tarefa concluída conservou seu ticket e uma cancelada permaneceu sem consumo. A aprovação pendente continuou aguardando decisão. O consumidor recuperou a tarefa em fila pela outbox e produziu um relatório com uma única tentativa de inferência. A origem permaneceu parada. Os 12 registros históricos de uso dos dois casos já processados foram preservados. Não houve reserva paga. A telemetria privada do worker registrou uma conclusão.

## Decisão durante a falha

Pause a admissão e os consumidores antes de trocar a fila. Preserve o banco de origem e o diário de revogações fora da réplica. Se o Redis ficar indisponível, mantenha os registros pendentes na outbox. Proíba a repetição manual de efeitos com recibo incerto. Reconcilie permissões e exclusões posteriores à cópia antes de iniciar consumidores. O ensaio verificou que a sessão antiga desapareceu, que o revisor revogado permaneceu sem acesso e que o registro apagado não retornou.

Interrompa a retomada se houver duplicidade, perda de uma revogação, ausência de telemetria ou divergência entre recibos. Mantenha a origem preservada e siga os [procedimentos de operação](runbooks.md). O recibo local em `.agentforge/evidence/095/continuity.json` guarda o resumo e o hash da cópia cifrada. O exercício não mede DNS, restauração de volumes gerenciados ou tráfego externo. Repita no destino aprovado com o mesmo manifesto, valide a chave de recuperação e registre a duração até a disponibilidade real.
