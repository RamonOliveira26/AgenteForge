# Artifact identity and human approval / Artefatos e aprovação

## Decision

A source commit identifies code. A signed manifest binds the exact image digests tested in staging. Promotion reuses these bytes. Readiness, approval and the destination's identity must all match. A successful Git push alone cannot authorize serving a new revision.

## Consequences

A operação depende da retenção do manifesto, das imagens e dos recibos fora do Git. Se um alvo divergir ou uma autorização vencer, o operador precisa repetir a conferência antes de continuar. Isso acrescenta trabalho no lançamento e permite identificar a versão anterior sem reconstruí-la. Uma migração incompatível exige planejamento de recuperação dos dados antes de trocar o tráfego.

See [target validation](../operations/targets.md) and [recovery](../operations/restore.md).