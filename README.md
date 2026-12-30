# AgentForge

[Português](#laboratório) · [English](#lab)

## Laboratório

Demonstração local de investigação com dados fictícios. A API guarda incidentes
e execuções no PostgreSQL. Um worker aplica regras determinísticas. O console
mostra as fontes ou a falta de evidências. O acesso exige login pelo Keycloak.
Mantenha o acesso em loopback. Não use dados reais.

Use Python 3.12, uv 0.14.0, Node 24.24.0, pnpm 11.25.0, GNU Make, Git e Docker
Compose v2. No Windows use WSL2 com integração do Docker Desktop. No PowerShell,
use `wsl -d Ubuntu -- make setup` e o mesmo prefixo para os outros alvos quando
as ferramentas estiverem instaladas nessa distribuição.

    make setup
    pnpm --dir apps/web exec playwright install chromium --only-shell
    make demo
    pnpm --dir apps/web dev

Abra http://127.0.0.1:5173. Entre como operator com a credencial gerada
em .agentforge/identity/forge-realm.json. Investigue INC-001 e depois INC-002.
Encerre o Vite antes do teste de navegador. Execute `make down` para encerrar
os serviços sem apagar os volumes.

## Lab

This authenticated local demo uses synthetic incidents, PostgreSQL and a
deterministic worker. Keep it on loopback and use fictional data only.
With the tools listed above, run the four commands from the repository root.
Open the console on port 5173 and choose English. Sign in as operator with
the generated password in .agentforge/identity/forge-realm.json. Investigate INC-001, reload
the report, then try INC-002. Stop Vite before running browser tests.
Run `make down` to stop containers and preserve volumes.

| Comando / Command | Escopo / Scope |
|---|---|
| make doctor | Ferramentas e portas / Tools and ports |
| make check STEP=020 | Python, OpenAPI, cliente e build / Python, OpenAPI, client and build |
| make smoke | Admissão e resultado no laboratório ativo / Admission and report on running lab |
| make verify PHASE=1 | Check, Compose, migração e Chromium / Check, Compose, migration and Chromium |
| make verify PHASE=2 | Fase 1, isolamento e acesso / Phase 1, isolation and access |
| make logs | Últimas mensagens / Recent service logs |

Execute `make down` antes da verificação completa para liberar a porta do
Keycloak. A verificação usa projetos e volumes temporários. O registro privado
fica em .agentforge/phase-2.json. O CI executa em pull requests.
Run `make down` to release the identity port before full verification.
Verification uses disposable projects and volumes. See the local report
in .agentforge/phase-2.json. CI runs on pull requests.

[Escopo / Scope](docs/project/scope.md) · [Arquitetura / Architecture](docs/adr/001-system.md)
· [Banco / Storage](docs/project/storage.md) · [Investigação / Investigation](docs/project/investigation.md)
· [Laboratório / Lab](docs/project/lab.md) · [Retomada / Resume](docs/project/tracking.md)
