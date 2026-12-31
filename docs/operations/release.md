# Release controller / Controlador de lançamento

Use `python scripts/af release plan --version 1.0.0` in a clean checkout. Review the target checks and permissions. The plan makes only read-only requests. Run `python scripts/af release run --version 1.0.0` once on the protected executor. Use `status` for the private checkpoint and `resume` for incomplete operations. To limit the controller to an eligible step use `phase --phase R3 --version 1.0.0`. Missing prerequisites return exit 2. Conflicts and failed checks return 1. Ongoing observations return 3. Success returns 0. A new configuration, version, digest or revision requires explicit reconciliation.

O modo `--mode rehearsal` usa um repositório local sem remote e dados de contrato em diretório exclusivo. O ensaio `uv run --no-sync python scripts/check_release.py` interrompe cada operação após o efeito e antes do recibo. A retomada consulta a tag real do Git local. As respostas de produção são simuladas e identificadas nesse modo. O relógio acelerado é exclusivo dos testes. Guarde o diário de operações e os recibos de deploy em armazenamento restrito, com exclusão mútua entre runners. Não reaproveite o diretório de um ensaio em homologação.

| Phase | Required evidence |
| --- | --- |
| R1 | Integrated SHA, complete history, branch protection and named successful checks |
| R2 | [Signed artifacts](artifacts.md) read back from the approved registry |
| R3 | [Staging](staging.md) acceptance and actual pod digests |
| R4 | [Readiness](readiness.md), protected approval, window and current monitor |
| R5 | [Controlled promotion](promotion.md) and preserved healthy revision |
| R6 | Monitoring armed before staging, stable windows or [incident recovery](rollback.md) |
| R7 | Verified annotated tag, exact assets, published page and downloads in the approved scope |
| R8 | Durable samples at 5 min, 30 min, 2 h and 24 h since full traffic |

O runner de observação é separado do executor de promoção. Configure apenas em infraestrutura autorizada. Vincule a revisão protegida e o digest, credenciais renováveis, uma URL HTTPS de telemetria, receptor de alertas e volume persistente privado em `AF_DURABLE_RECEIPTS`. O workflow manual observa até 26 horas e grava os horários em UTC. Confirme o início pelo primeiro recibo recente. Em cada ciclo o processo lê o manifesto, a identidade do cluster e a telemetria, e valida a versão externamente quando há tráfego. O serviço de monitoramento precisa detectar falta de execução e alertar independentemente do próprio runner. Se o processo cair, reinicie com o mesmo volume. Uma lacuna não pode ser preenchida com leituras futuras.

Supply the target bindings and trust roots outside the checkout. Use protected `AF_APPROVED_WINDOW`, `AF_PRODUCTION_APPROVAL`, `AF_APPROVED_PUBLICATION` and `AF_ROLLBACK_APPROVAL` for their exact authorized digests. Configure `AF_APPROVED_VISIBILITY` and the distribution license explicitly. Provide GitHub CLI and short-lived, repository-scoped authorization on the publication executor only. The controller never changes repository visibility, branch rules or project permissions. The release remains blocked if the deployment, monitor, distribution rights, real model or checks lack confirmation.
