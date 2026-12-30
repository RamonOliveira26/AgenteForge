# Quality checks / Integração contínua

The [workflow](../../.github/workflows/check.yml) runs on pull requests and pushes to main. Its jobs have read-only repository contents permission on ephemeral hosted Linux runners. No deployment credential or write token is required. Checkout uses the full history and disables credential persistence. Review [checkout](https://github.com/actions/checkout/commit/d23441a48e516b6c34aea4fa41551a30e30af803) and [setup-node](https://github.com/actions/setup-node/commit/249970729cb0ef3589644e2896645e5dc5ba9c38) before changing their pinned SHAs. Follow [GitHub secure use guidance](https://docs.github.com/en/actions/reference/security/secure-use).

| Job | Local equivalent |
| --- | --- |
| engineering | `make check STEP=085`, `uv run --no-sync python scripts/check_ci.py`, `uv run --no-sync pytest -q --cov=packages.core --cov-report=term-missing --cov-fail-under=85` |
| integration | `make verify PHASE=8` with browsers, Docker and dedicated disposable services |
| supply | Build the lab image, refresh the pinned scanner database and run `make supply-chain` |
| trusted-revision | Check GitHub branch protection and the exact integrated SHA after the three successful jobs |

O quarto job só executa em um push para main protegida. Nenhum job ignorado, cancelado ou pendente serve como aprovação. Exija os três primeiros por regra do repositório para integrar alterações e confira a proteção no instante da promoção. O workflow de validação não aplica regras de branch, aceita PR, publica artefatos ou implanta serviços. O teste local de cenários usa eventos sintéticos. Guarde a URL e o resultado efetivo de cada execução do GitHub separadamente.

Instale as versões indicadas no workflow e no arquivo de ferramentas. A cobertura mede linhas executáveis de `packages/core`. Uma mudança de escopo ou exclusão de linhas exige revisão. As rotinas com modelos locais e as observações externas são verificações adicionais ligadas ao manifesto.


## Rebuilding the base / Reconstrução da base

The integration job allows four hours for cold runs. The project keeps its individual service deadlines. The reader test sends an empty envelope from the API network and expects HTTP 422 before opening its transaction. This tests application routing and input rejection in addition to TCP readiness. Authorized and revoked reads still use the registered time limit of 1.5 seconds.

The clean build exposed a removed Alpine package revision. Both Python Dockerfiles now use `sqlite-libs=3.54.1-r2` from the signed Alpine 3.25 main index. The CI regression compares the complete runtime base across the lab and deployment Dockerfiles. For a future repository change, inspect the package policy on the pinned base, update both definitions, rebuild and scan the result. A cached layer alone cannot demonstrate that a fresh installation works.

Para reproduzir a medição, use `uv run --no-sync pytest -q --cov=packages.core --cov-report=term-missing --cov-fail-under=85`. Para a varredura, siga os [comandos do inventário](supply.md). A integração usa dados sintéticos e volumes descartáveis. Execute-a com as portas de laboratório disponíveis.
