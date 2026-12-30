# Execuções / Live runs

Em /runs, escolha uma revisão executável, o caso e a estratégia. A admissão
é idempotente. Cada sinal SSE atualiza o snapshot e o histórico persistido.
Depois de uma falha de rede, a página recupera o estado na próxima conexão.
A reexecução cria uma filha independente, sem copiar aprovação anterior.

Only live executions allow cancellation. Terminal ones allow replay.
The detail panel distinguishes measured quantities and missing prices.
Run python scripts/check_live.py for the browser test.
