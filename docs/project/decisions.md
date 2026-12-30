# Decisão / Decision

A operação POST /api/v1/approvals/{id}/decisions recebe veredito, motivo,
versão esperada e digest do pedido. O resultado é registrado junto com o
novo estado e uma única entrada de entrega. Recusas de acesso e decisões
concorrentes ficam na trilha sem expor o motivo privado.

The worker verifies the distinct approver's membership at use time. Changed
arguments, expired decisions and lost authority prevent mutation. Exercise
the invariant with scripts/check_approval.py.
