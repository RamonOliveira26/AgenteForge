# Escalonamento / Scheduling

O escalonador escolhe a organização ativa que esperou mais turnos. O worker
recebe apenas o identificador autorizado pelo escalonador. As leituras de jobs
permanecem sob as políticas de linha. O laboratório admite 20 tarefas por
organização, com até duas em paralelo, quatro simuladas no total ou uma
inferência local. Chamadas idempotentes já atendidas retornam o recibo original.

GET /api/v1/queue reports organization-scoped backlog, oldest age and a rough
wait estimate when completed samples exist. At capacity or concurrent contention
the caller receives 429 and can retry using the same idempotency key. Human
approval releases the execution slot.
