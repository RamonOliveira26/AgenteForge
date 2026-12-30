# Consumo / Usage

GET /api/v1/runs/{id}/usage retorna subtotais por tipo, origem da medição e moeda.
A contagem de tentativas se refere a cada subtotal. Não some as linhas de entrada
e saída para calcular o número de chamadas. Um valor monetário ausente indica
preço ou quantidade desconhecidos. Custos de infraestrutura ficam separados.

A trusted operator imports a price revision with source and UTC effective time
in currency per million tokens. Pin the revision at admission. Runtime has no
price write permission. Record interrupted attempts with unavailable quantities
unless the provider reports usage. Run python scripts/check_members.py to exercise
two synthetic prices, replay, infrastructure costs and the HTTP reconciliation.
