# Deadlines e cancelamento / Cancellation

O laboratório começa com cinco minutos por execução, teto de 120 segundos
por chamada, 32 passos, 8 chamadas e 32.768 tokens. A reserva de capacidade
usa um limite conservador de entrada em bytes. Custos realizados são registrados
separadamente. Em cancelamento, o provedor observa o sinal entre blocos. A
versão persistida impede que um resultado atrasado substitua o cancelamento.

Only timeout, capacity (including HTTP 429), and availability errors are retried.
Two retries are allowed, with exponential jitter, a stored wake time and no
worker held while waiting. Inspect scripts/check_controls.py for fault injection.
