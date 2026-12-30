# Rastreamento / Tracing

Use o complemento ops/tracing.yaml em conjunto com compose.yaml e
ops/identity.yaml no laboratório. O endpoint do coletor é privado e o Jaeger
usa armazenamento transitório e uma porta aleatória de loopback.
Consulte a porta pelo comando docker compose port jaeger 16686 com as
mesmas opções de projeto. Somente operadores locais devem acessar esse host.

A API inicia um contexto independente dos cabeçalhos públicos. O traceparent
W3C vai para run_traces na mesma transação da execução e é reaproveitado
em cada geração da outbox. A fila recebe só o contexto, a geração e a chave
de execução. Exceções, texto de prompts, variáveis e cookies ficam de fora.
A amostragem no laboratório instrumentado é integral, para verificar cada
fronteira em pequena escala. Fila de exportação limitada, sem garantia de
entrega de telemetria após falhas. O banco continua sendo a fonte de verdade.

Run python scripts/check_trace.py for an isolated delayed delivery, failed
publication and successful retry. Look up the printed trace ID in Jaeger.
Check api.admit, outbox.publish, queue.send, queue.receive, worker.attempt,
graph.execute, tool.read and model.generate. The additional outbox span is
an expected retry. Search JSON logs by trace_id and span_id. Disabled by
default outside the tracing overlay. No remote export is configured.
