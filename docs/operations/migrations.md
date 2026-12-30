# Expandir primeiro / Rolling schema changes

Execute `python scripts/check_migrations.py` com o histórico até 073.
A prova usa uma instalação vazia, dados da aplicação anterior, snapshot
pg_dump em formato custom, dois jobs simultâneos e uma leitura autenticada
pela API anterior. A camada de dependências deve ser idêntica entre as
duas árvores nesse teste. Se mudar, construa a imagem anterior separadamente.

1. Confirme destino, histórico, backup restaurável e espaço para ambas as
   revisões. Mantenha a aplicação anterior atendendo. Use a identidade de
   manutenção para expandir. O bootstrap local está limitado ao laboratório.
2. O job segura um advisory lock de sessão durante a atualização, criação
   dos checkpoints e seed. O Alembic também serializa a transação de DDL.
   Falha ao obter a trava encerra a tentativa. Leia a revisão antes de repetir.
3. A coluna finished_at é anulável. A versão anterior continua gravando
   sem conhecer a coluna. O trigger preenche novas conclusões. Faça eventual
   backfill por lotes a partir do último evento, com taxa limitada.
4. Espere readiness da nova revisão. Pare novas admissões na antiga e envie
   SIGTERM aos workers antigos para encerrar após o tick atual. Observe leases,
   mensagens pendentes, aprovações e versões dos checkpoints. Preserve leitores
   das revisões antigas até esgotar todos os trabalhos e o prazo de reversão.
5. Se falhar, retorne o tráfego ao binário anterior mantendo a expansão.
   Corrija para frente. Restaure em isolamento se houver perda de dados.

A future incompatible contract requires a new compatibility boundary,
an explicit inventory of consumers and separate approval. Rehearse before
removing old columns. Never rely on destructive downgrade in a rolling update.
