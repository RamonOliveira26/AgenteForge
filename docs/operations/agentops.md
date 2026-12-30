# Investigação operacional / AgentOps

Execute `make verify-agentops` na raiz após o setup do laboratório.
O teste prepara um projeto Compose descartável. O recibo privado fica em
`.agentforge/evidence/070/agentops.json`. Use os identificadores apenas
durante o ensaio. Depois, o laboratório e as sessões são descartados.

1. Abra o INC-001 de Aurora e confira id, workflow e agent no recibo.
   A chave trace liga a admissão aos spans do Jaeger. O ensaio interrompe
   a publicação após enviar ao Redis e verifica a reentrega. Mais de um
   envio é esperado. Dois relatórios finais seriam uma falha.
2. Compare events com a espera de aprovação e a conclusão. O operador
   recebe 403 ao tentar decidir e um administrador distinto aprova a
   solicitação. Confirme tool.ticket no trace e o recibo do simulador.
3. Concilie a soma dos tokens estimados em usage com usage_entries e a
   consulta ao Prometheus. O ensaio tem uma única execução. Em uma janela
   com tráfego concorrente, separe as execuções no banco antes da soma.
4. O teste envia QueueStalled duas vezes ao Alertmanager local, confere
   uma única notificação e resolve o alerta. A injeção ocorre no mesmo
   ambiente. Nenhum incidente real foi atribuído ao caso.
5. Verifique o diagnóstico e as três citações de referência. Os hashes de
   offline_campaigns vinculam os relatórios agregados. O caso de demonstração
   fica fora da amostra reservada.

## Diagnosing a regression

Compare matching dataset, model digest, strategy and environment. A lower
share of grounded answers across two full windows warrants inspection.
Check changes in incident mix, then compare missing sources, revocations,
time limits and usage per step. Confirm the finding on labeled development
data before changing a prompt. Observational alerts cannot establish cause.
Never tune against the reserved answer key.

In the [held-out comparison](../project/benchmark.md), the local team
identified 111 causes out of 120 versus 60 for the single agent. Fully
supported resolutions were almost tied, 56 versus 55. The team consumed
71651 tokens versus 41679, with p95 of 9.42 s versus 4.01 s. Neither arm
met the citation or abstention requirements. Keep publication blocked for
this model. For deterministic triage, the single agent met all reference
checks with lower offline latency. No live service SLO follows from these
offline measurements.
