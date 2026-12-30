# Idempotência / Idempotency

Use Idempotency-Key em POST /api/v1/runs e POST /api/v1/invitations.
Repita a mesma chave e o mesmo corpo após uma resposta perdida.
Organização, ator e operação delimitam cada chave. Reutilização com outro
corpo retorna 409. A chave volta a ficar disponível após 24 horas.

Claims and outputs commit together. Concurrent callers receive the saved
admission response even after the run changes state. Reuse is guaranteed for
24 hours. Expired claims can be replaced on use. Local invitation retries
recreate the same token with a dedicated lab secret and the claim UUID.
The ledger contains the invitation ID only. Rotate the secret after draining
outstanding invitations. The delivery adapter runs only for the first request.
