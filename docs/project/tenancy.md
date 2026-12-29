# Acesso ao banco / Database access

A migração cria a identidade interna do administrador de cada organização
de laboratório. Os sujeitos com emissor urn:agentforge:lab são registros
sintéticos de inicialização. Não aceitam login. A desativação de usuário
também desativa vínculos e falha se remover o último administrador ativo.
Uma associação de grupo exige uma participação na mesma organização.

O serviço migrate usa o proprietário do laboratório. A API e o worker recebem
apenas o login forge_app, sem privilégio de criação de objetos ou BYPASSRLS.
A separação de papéis ainda não oferece isolamento por linha.

The migration creates a synthetic administrator record for each lab tenant.
These internal records cannot sign in. User deactivation disables memberships
and fails if it removes the last active administrator. Group membership requires
membership in the same tenant. Only the migration service uses the database
owner. API and worker use forge_app without schema creation or BYPASSRLS.
Row isolation requires an additional policy layer.

Run python scripts/check_tenancy.py for upgrade and rejection tests.
Run python scripts/check_storage.py for migration from an empty database.
