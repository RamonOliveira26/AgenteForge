# External targets / Destinos externos

From the root, run `python scripts/af preflight --target staging` and `python scripts/af preflight --target production`. Neither invocation deploys. Exit 2 means blocked. Inspect the boolean matrix in the command output. Missing or unapproved settings cause an early return before cluster or network access.

Use [the example](../../ops/targets.example.yaml) as the shape of the ignored `.agentforge/targets.local.yaml` file. Alternatively supply the full object via `AF_TARGETS_JSON`. Keep all secret values in the service that owns them. Specify seven distinct names under `secret_refs` for runtime, migration, oidc, session, test, model and tls. Use a dedicated namespace per environment, a separate issuer, the kube-system namespace UID as cluster identity, the exact active context, an HTTPS origin with no path and a registry namespace without scheme. The current cost policy supports local inference with zero paid budget.

O titular deve revisar a configuração efetiva antes de autorizar o perfil. A impressão digital é o SHA-256 do objeto completo normalizado por `Configuration.fingerprint()`. Forneça `AF_APPROVED_CONFIG_SHA256` e `AF_APPROVED_ACCOUNT` pelo ambiente protegido, fora da árvore Git. O preflight confere o remote, a permissão da operação, o contexto, a identidade autenticada e a existência dos nomes dos Secrets. A descoberta OIDC usa HTTPS, sem redirecionamentos, e a consulta ao registro aceita o desafio de autenticação.

The platform operator supplies `inspection.json` in the namespace ConfigMap `agentforge-service-validation`. Validate its exact content hash via `AF_APPROVED_INSPECTION_SHA256` from a separate trusted channel. Use the `Inspection` schema for service identity, Redis TLS, PostgreSQL, quota capacity, backup reference and a measured restoration timestamp, RPO and RTO. Require an actual restore within 24 hours. Only the names of Secret objects are requested for display. Protect all runner logs and use a restricted identity. A positive matrix still needs release-specific readiness and an authorized deployment.

Para um namespace já criado e sem workloads, `python scripts/af bootstrap --target staging` faz a validação no servidor. O modo `--apply` exige autorização específica em `AF_BOOTSTRAP_APPROVED` com o nome do ambiente. O chart de bootstrap instala somente a política inicial de isolamento. Banco, fila, quotas, controlador de ingresso, gestão de certificados e identidades continuam sob responsabilidade da plataforma.


## Verificação reproduzível / Verification

Run `uv run --no-sync python scripts/check_targets.py` with Helm available. It supplies an empty configuration in each child process, checks the two refusal codes, lints the bootstrap chart and verifies that only a namespaced NetworkPolicy renders. The tests in `tests/test_preflight.py` exercise swapped or stale observations, absent permissions, invalid URLs, incomplete bindings and restore limits.

Na verificação local dos dois perfis, o repositório correspondeu ao configurado. Ambos retornaram `BLOCKED` antes de acessar um cluster. Não houve implantação, criação de namespace ou validação de serviços externos. A instalação do modelo no computador de desenvolvimento não comprova sua disponibilidade em outro ambiente.
