# Interrupção / Human gate

A opção request_ticket inicia uma análise para revisão. Uma abstenção nunca
gera pedido. A recomendação inclui ID de incidente e a operação fixa do
simulador. A aprovação se refere ao fluxo, à execução e aos argumentos exatos.

The gate uses a dedicated LangGraph thread derived from the tenant and run.
The worker persists the waiting state, releases its lease and returns. Run
scripts/check_approval.py to stop and restart all four local services while
a review is pending. No tool runs during the interruption.
