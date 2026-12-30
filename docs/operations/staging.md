# Staging / Homologação

Use `uv run --no-sync python scripts/check_staging.py` in a [local cluster](cluster.md) with the [artifact prerequisites](artifacts.md). A temporary registry, CA and signing key are scoped to this run. The process verifies every image and the Helm package, imports the exact OCI bytes into containerd, inspects the running IDs and compares the HTTP version. It exercises an unreachable migration database and an invalid readiness endpoint separately. Each namespace starts empty. These are synthetic workloads.

No ambiente protegido, use `python scripts/af deploy staging --manifest "$AF_RELEASE_DIR/release-manifest.json"`. O fluxo manual em `main` protegida executa o mesmo comando. O runner efêmero deve obter uma identidade de curta duração para o contexto aprovado, vincular repositório, workflow, revisão e ambiente no emissor e fornecer a validade UTC em `AF_KUBE_CREDENTIAL_VALID_UNTIL`. Não grave credenciais no Git. O operador da plataforma precisa configurar as proteções e os vínculos antes do primeiro uso. Forneça as âncoras de [preflight](targets.md), `AF_ENVIRONMENT`, `AF_TRUSTED_REVISION`, `AF_BUILDER_TRUST`, `AF_BUILDER_ID` e o digest autorizado em `AF_APPROVED_MANIFEST`. O diretório deve conter o chart verificado.

The platform supplies two suspended CronJob templates, `agentforge-backup` and `agentforge-acceptance`. Each run creates one Job and expects a matching ConfigMap restricted to the job identity, with the manifest digest, cluster UID, UTC timestamp and PASS for every named check. Backup requires a verified recovery point. Acceptance requires OIDC, real inference, telemetry, isolation, approval, usage and streaming on the isolated revision. Missing proof blocks the rollout. Persist the private receipt directory across runner replacements. Reconcile partial state with Helm, job records and the live version before any retry. These bindings are prerequisites for external acceptance.


## Local import / Importação local

The staging drill prepares a single OCI layout in memory. Each content digest appears once even when the API, worker and migrator use identical layers. The importer validates lengths, configuration identities and content digests and refuses image sets larger than 128 MiB of compressed blobs. The local node must have free space for that archive, a 512 MiB fixture allowance and a 1 GiB reserve. Provision more for a cold node pull.

Execute `python scripts/check_identity.py` no laboratório com Keycloak e `uv run --no-sync python -m scripts.check_ollama` com as [referências do modelo](../project/ollama.md) para os testes independentes. O teste de [observabilidade](../project/tracing.md) usa serviços isolados. Essas verificações locais não substituem a aprovação por digest do ambiente de homologação.
