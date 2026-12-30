# Roteamento / Routing

A configuração do servidor define provedores, versões, prioridades, capacidades,
organizações e classes de dados. O custo máximo de cada tentativa reduz o saldo
do pedido. Uma opção paga exige callbacks de reserva e liquidação. A política
restringe também as classes de erro que permitem uma nova tentativa.

Deadlines are monotonic and shared across attempts. The router buffers output
until completion to avoid emitting two competing answers. Transient failures
open a per-process breaker scoped to tenant and provider for 30 seconds.
Attempt IDs, outcome and elapsed time are available without payloads on the
decision or RoutingError. The breaker is an optimization, never a spending guard.
