# Console

Use Node 24.24.0 e pnpm 11.25.0 no diretório apps/web. Inicie a API
do laboratório com make up na raiz do repositório. A página de estado
consulta /version pelo proxy do Vite. A variável AF_LAB_API só altera o
destino do proxy de desenvolvimento. Não inclua credenciais em variáveis VITE_.

Use Node 24.24.0 and pnpm 11.25.0 in apps/web. Start the lab API with make up
from the repository root. The status page reads /version through the Vite
proxy. AF_LAB_API overrides the development proxy target. Keep credentials
out of VITE_ variables.

    pnpm install --frozen-lockfile
    pnpm generate
    pnpm typecheck
    pnpm test
    pnpm build
    pnpm exec playwright install chromium --only-shell
    pnpm dev

Revise o cliente gerado ao alterar a API. Review generated types on each API change.
Após encerrar o laboratório, rode `python scripts/check_demo.py` na raiz.
Stop the lab before running this browser suite from the repository root.
