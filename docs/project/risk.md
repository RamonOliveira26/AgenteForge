# Modelo de ameaças / Threat model

Review the matrix at every boundary change. Owners below name the component
responsible for the decision. The test identifier is a pytest node in this
repository. A test documents a specific guarantee with the residual exposure
listed alongside it. Run `python scripts/check_risk.py` for the registry and
resolved Compose permissions, then `make check STEP=071` for the tests.

| Boundary | Asset | Risk | Control | Owner | Severity | Test | Residual risk |
|---|---|---|---|---|---|---|---|
| identity | OIDC session | Wrong party signs in | Validate issuer, audience, expiry and nonce | API | critical | tests/test_tokens.py::test_signed_identity_claims | Real issuer configuration pending |
| identity | Tenant actions | Role confusion | Deny missing role grants | Core | critical | tests/test_policy.py::test_matrix | Shared database principal in lab |
| input | Evidence | Instructions embedded in source | Restrict fields and authority | Core | critical | tests/test_content.py::test_source_instructions_do_not_grant_authority | Plausible false statements remain possible |
| models | Model inputs | Unauthorized remote fallback | Check profile and tenant before invocation | Models | critical | tests/test_routing.py::test_policy_and_breaker | Host operator can inspect local inputs |
| tools | Ticket | Self approval | Enforce distinct principals | Core | critical | tests/test_policy.py::test_combination_and_self_approval | Collusion requires audit review |
| tools | Tool access | Excess privilege | Intersect scopes and check revocation | Tools | critical | tests/test_tools.py::test_authority_and_validation | Lab simulator only |
| queue | Delivery | Premature acknowledgement | Acknowledge durable completion | Worker | critical | tests/test_delivery.py::test_ack_after_commit_only | Redelivery still needs downstream idempotency |
| export | Report | Revocation during assembly | Recheck access before returning | API | critical | tests/test_compare.py::test_revocation_while_assembling_export | Cannot recall a downloaded copy |
| build | PR token | Pipeline writes repository | Read-only contents and pinned actions | CI | critical | tests/test_risk.py::test_build_permissions | Runner and package compromise need separate review |
| operations | Lab volumes | Accidental production mutation | Require local profile | Ops | critical | tests/test_lab.py::test_production | Privileged host access is outside this check |
| operations | Credentials | Cross-purpose read | Bind purpose, tenant and mount | Ops | critical | tests/test_credentials.py::test_scope_rotation_and_redaction | A host administrator controls the mount |

## Decisões para o laboratório

* API e worker usam o mesmo papel forge_app com contexto de organização.
  As permissões de tabela concedidas ao processo excedem as de uma única rota.
  A confiança no código que define o contexto permanece. Antes de produção,
  separar contas de serviço e confirmar concessões mínimas no destino.
* A API participa de edge para identidade. O worker usa redes internas e tem
  acesso ao simulador de ações. Os dois executam como 65532, com raiz somente
  leitura, sem capabilities e sem elevação. Somente o processo de manutenção
  recebe a credencial de proprietário do banco entre os clientes da aplicação.
  Manter esse processo fora do caminho de requisições.
* Este escopo cobre compose.yaml base e o workflow de verificação de PR.
  Acesso do operador ao Docker permite leitura de variáveis. Restringir o
  host a dados sintéticos. RBAC do cluster, saída de rede, segredos externos,
  identidade da esteira e isolamento do destino ainda exigem prova antes da
  promoção. Não conceder acesso de escrita por uma contribuição externa.
