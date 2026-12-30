# Checkpoints

A identidade de recuperação deriva da organização, da execução e da versão
do esquema. Retomar usa exatamente o mesmo thread e a próxima etapa pendente.
Reprocessar a partir de uma versão anterior exige uma execução filha vinculada
a parent_id, com um novo thread. Não aceite IDs de thread fornecidos pelo cliente.

The migration role initializes the dedicated PostgreSQL schema and row policies.
The application opens a dedicated, scoped session and closes it after each
operation. Run scripts/check_members.py for a cross-process resume and denial checks.
