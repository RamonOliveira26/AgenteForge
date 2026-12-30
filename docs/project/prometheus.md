# Métricas privadas / Private metrics

O complemento ops/metrics.yaml habilita coleta a cada cinco segundos e
retém seis horas em memória. Sem portas publicadas. A API mede o tempo até
os cabeçalhos e conta admissões novas. O worker mede tentativas e duração
ativa. Baldes incluem 500 e 800 ms, 10 s e 120 s. A idade é calculada desde
a admissão. O número de execuções em andamento indica uso de capacidade.

Lab ledger aggregates describe the reference tenant only. Use one scraping
target for ledger totals. Do not sum duplicate copies across replicas.
Process counters reset on restart. Persisted totals come from PostgreSQL.
Measured USD excludes unpriced entries. Missing rates yield no sample.
The script scripts/check_metrics.py compares series at five and 25 distinct
run IDs and checks the final ledger. Protected traces retain correlation
without publishing identifiers as metric labels.
