# Investigação simulada / Simulated investigation

Execute make up e depois pnpm --dir apps/web dev. Abra http://127.0.0.1:5173,
selecione INC-001 e clique em Investigar. A URL contém o ID da execução após
o envio. Atualizar a página recupera o relatório. INC-002 não tem fontes
suficientes. O terceiro incidente mostra uma recuperação do destino.
Nenhum modelo pago ou serviço externo participa da simulação.

Run make up and pnpm --dir apps/web dev. Select INC-001 and start an investigation.
Refresh to recover the report from the run ID in the URL. The second case lacks
evidence. The third records a temporary outage. This simulation runs no paid models.
The worker processes a case in one PostgreSQL transaction using a row lock.
A crash before commit rolls it back. Events become visible together after commit.
This small lab path has no streaming, external effects or long-running inference.

Run python scripts/check_demo.py with the web dependencies and Chromium installed
to exercise the browser against a fresh database.
