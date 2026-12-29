# Isolamento no PostgreSQL / PostgreSQL isolation

A aplicação conecta com forge_app. Cada transação de negócio vincula a
organização pelo servidor. No laboratório a função lab_tenant só pode resolver
a organização Aurora ativa. Associações e papéis continuam obrigatórios.
O acesso direto a tabelas de negócio sem contexto retorna zero linhas.
Não aceite o ID da organização do navegador para vincular uma transação.

Migrations use a separate privileged login. Use local_scope for lab business
operations and bind only a server-authorized tenant in a fresh transaction.
The transaction-local setting expires on commit or rollback. Restrict privileged
jobs to an explicit tenant. Use a matching composite foreign key, ENABLE and
FORCE ROW LEVEL SECURITY, and both USING and WITH CHECK for new tenant tables,
including checkpoints. The role must not own them or have BYPASSRLS. Session
and login records are pre-tenant and addressed by opaque handle hashes.

The storage integration test grants additional write permissions to the
disposable runtime role to exercise policies independently of table grants.
It checks two tenants with the same incident identifier through one pooled
connection, including the context-free state before and after reuse.
