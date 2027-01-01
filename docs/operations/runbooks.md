# Incident desk / Operação e escalonamento

Estes procedimentos partem da raiz do checkout preparado com `make setup`. Use Docker local e portas de teste livres. Encerre a demonstração antes dos ensaios isolados. Registre horário UTC, revisão, ambiente, comando, código de saída e resultado expurgado em armazenamento privado. Nunca anexe arquivos de configuração, dados de sessão ou um dump a um chamado.

For a live incident, confirm the exact target first with `python scripts/af preflight --target production` or `python scripts/af preflight --target staging`. Require PASS and a separate operation-specific approval for changes. An unavailable identity, missing audit trail or stale recovery proof stops promotion. Keep the last trusted state. The commands below exercise isolated controls. Do not point lab scripts at real workloads.

| Sinal e contexto | Comando de laboratório | Resultado esperado e prova | Quando parar e a quem recorrer |
| --- | --- | --- | --- |
| Falha geral de inicialização | `make doctor` e `python scripts/check_lab.py` | Portas disponíveis antes do teste, reconexão e marcador de persistência após reinício. Guarde versões e saídas. | Se um processo alheio ocupa a porta, não o encerre. Solicite orientação ao operador da plataforma. |
| [Fila parada](alerts.md#queuestalled) | `python scripts/check_storage.py` | Após a volta do Redis e a revogação de acesso, o worker cancela a tarefa. Confira um único evento de revogação e uma única conclusão na outbox mesmo com entrega duplicada. | Pare diante de efeito duplicado, perda de concessão ou compromisso incerto. Acione o responsável por execução e preserve a fila. |
| [Modelo indisponível](alerts.md#providerdown) | `uv run --no-sync python -m scripts.check_ollama` após [fixar o modelo](../project/ollama.md) | JSON válido de INC-001. Registre versão, modelo e duração. | Recuse troca de digest, credencial de terceiros ou fallback pago. Acione quem administra a inferência. |
| [Reserva ou preço ausente](alerts.md#tokenbudget) | `python scripts/check_members.py` | Duas vagas limitam a concorrência. Uma chamada paga sem tarifa é recusada. Guarde contagens. | Mantenha valores incertos reservados. O titular do orçamento aprova novo teto após a reconciliação. |
| Leitura de outra organização ou permissão revogada | `python scripts/check_tenancy.py` e `python scripts/check_storage.py` | Acesso cruzado bloqueado e execução revogada. Registre apenas escopo e decisão. | Suspenda acesso afetado, preserve trilhas e contate o responsável por segurança em canal privado se houver exposição. |
| [Backup ausente ou vencido](alerts.md#backupfailed) | `uv run --no-sync python scripts/check_recovery.py` | Confira [restauração](restore.md), RPO até 900 s, RTO até 1800 s e um único ticket. | Isole a réplica em caso de divergência ou revogação perdida. Escale para banco e segurança antes de servir tráfego. |
| Rotação ou manutenção de consumidores | `python scripts/check_rotation.py` | [Rotação](rotation.md) com pausa, sessão revogada e retomada. Guarde transições e contagem de efeitos. | Mantenha a pausa se a credencial antiga continuar válida ou a nova falhar. Acione a equipe responsável pela identidade. |
| [Erro após mudança](alerts.md#httpbudget) | `uv run --no-sync python scripts/check_rollback.py` com os [pré-requisitos](rollback.md) | Tráfego na versão estável ou resposta de manutenção na primeira instalação. Guarde digest, origem e condição da fila. | Se a versão do banco for incompatível, preserve os dados e convoque a autoridade de mudança. |
| Registro temporário encerra durante a integração | `uv run --no-sync python scripts/check_artifacts.py` em clone limpo com Docker local | Exija autenticação mútua, rejeição de digest alterado e reutilização da imagem. No Linux, o processo precisa do UID que criou a chave privada e de armazenamento próprio gravável. Registre o resultado sem chaves. | Se falhar, pare a entrega e procure o operador do executor. Preserve as permissões restritas e a validação TLS. |
| [Telemetria ausente](alerts.md#telemetryunavailable) | `python scripts/check_dashboards.py` | Receptor sintético registra a falha e sua resolução. Registre horários e regra. | Sem sinais confiáveis, bloqueie promoção e solicite revisão de observabilidade. |

A pessoa responsável por cada função deve aceitar o acionamento antes do lançamento. A equipe precisa cadastrar um receptor real e testar entrega e resolução. O receptor local não envia mensagens externas.

## Capacity and monthly cost / Capacidade e custo mensal

| Recurso | Evidência disponível | Limite de interpretação |
| --- | --- | --- |
| Computação | Intel Core i7-1255U, 16 GB de RAM no host, cerca de 7,6 GiB disponíveis ao Docker | Menor configuração registrada neste ensaio. A memória de pico de cada serviço precisa ser medida no destino. |
| Serviço determinístico | [25 usuários, 10 min estáveis](load.md) após aquecimento | A carga exclui geração por modelo real. |
| Inferência local | [Llama 3.2 1B quantizado](../project/benchmark.md) com 807,7 MB de pesos | Inclua memória de contexto e cache. Sem aprovação de qualidade para uso real. |
| Disco temporário | Aproximadamente 2 GB para a base de vulnerabilidades descompactada, além das imagens e volumes | Use a margem de segurança do laboratório e interrompa em caso de alerta de disco. |

Run `python scripts/monthly_cost.py ops/cost.example.json` for an illustrative month. Replace the quantities with billed usage and insert rates quoted in a single currency. Use decimal strings. The example uses 730 hours per continuously provisioned instance, GiB-month for storage, GiB for transfer, kWh for electricity and millions of tokens for inference. Divide raw token counts by one million. Include backups separately. Avoid double counting energy bundled into compute rates.

A rate of null means unknown. Zero quantity contributes zero. Each line multiplies quantity by rate. Only the final totals are rounded to cents. A nonzero quantity with a missing rate leaves the total unknown and preserves the known subtotal. Add separately priced taxes, staff, support and one-time setup costs outside this estimate. No operation here creates a financial commitment.