# Executor separado / Isolated executor

O serviço readers recebe somente trechos sintéticos por HTTP na rede interna.
Não possui credenciais do banco, da fila ou de implantação. A identidade do
destino e as operações são fixadas pelo servidor. Nenhuma porta é publicada.

The broker allows four parallel readers, enforces a per-operation timeout
and caps input and output bytes. Redirects, encoded bodies, unregistered
contracts and unknown operations are rejected. Only names, revisions and
latency are logged. Use the isolated lab for tests.
