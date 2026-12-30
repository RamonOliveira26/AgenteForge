# Entrega / Delivery

Uma transição para queued cria uma entrada de outbox na mesma transação dos
eventos. O despachante publica somente identificador e geração no stream da
organização. Mensagens inválidas são isoladas sem copiar seu conteúdo.

Each worker uses the same consumer group. A delivery is acknowledged after the
PostgreSQL transaction finishes. If the producer crashes between XADD and its
commit, a replay is safe because the consumer checks generation and completion.
The periodic dispatch also repairs lost broker data. Run scripts/check_storage.py.
