# Indicadores / Dashboard

A janela conta execuções iniciadas no intervalo UTC [início, fim).
O sucesso considera estados terminais, inclusive falhas e cancelamentos.
O p95 considera as execuções concluídas com registro de tempo disponível e
inclui a espera pela decisão humana. A fila conta as execuções da janela
ainda em espera ou em nova tentativa. O teto diário é o atual.

Unpriced usage stays unknown. Sample counts distinguish zero records from
measured zero. Links preserve the filter and the original UTC interval. The
list uses a stable creation-time and identifier cursor. Run
python scripts/check_baseline.py for independent SQL checks.
