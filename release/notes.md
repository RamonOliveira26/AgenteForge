# AgentForge 1.0.0

## Scope

A versão reúne console bilíngue, API, worker, migração e avaliação offline para investigar incidentes com fontes verificáveis.

This candidate bundles a bilingual incident investigation console, tenant-scoped API, durable worker, migration job and offline evaluation tools. The release number is declared in the root pyproject.toml. Run `uv run --no-sync python scripts/versioning.py` to verify the derived surfaces.

## Upgrade

Antes de atualizar, pare os consumidores, preserve volumes, identidades e uma cópia protegida. Verifique o esquema 0033. Em caso de falha, restaure a rota e os consumidores da versão aprovada. Planeje a recuperação dos dados separadamente.

For an existing lab, run `make down` and preserve the data volumes, identity files and local settings together. Back up before changing the schema. Review the migration and restore procedures. For an external target, use an independently provisioned schema at revision 0033 and verify the database roles before rollout. Stop if the previous build cannot read the expanded schema. A traffic rollback cannot undo a destructive migration.

## Compatibility

A API usa a versão v1. Preserve as versões de agentes e fluxos vinculadas aos checkpoints de formato 1.

Clients use the v1 paths and the checked-in OpenAPI contract. Accept additive fields. Regenerate clients and test them before upgrading. Checkpoints require format 1 and the matching workflow and agent versions. Drain incompatible queued work before switching consumers. Reject unknown checkpoint formats.

## Limitations

Consulte o [índice de evidências](evidence.md) e o [contrato da versão](v1.0.0.yaml) antes de promover a candidata. A avaliação com o modelo local alcançou 55 e 56 acertos sustentados em 120 tentativas por estratégia, abaixo da meta de 80%. A promoção permanece bloqueada.

Review the [qualification results](../docs/project/qualification.md) before considering deployment. Both strategies failed the cause accuracy threshold. Repeat the campaign on the approved target and revision. The version number and these notes confer no publication rights or production approval.

A demonstração usa tickets fictícios. O Llama local não atingiu todas as metas. A distribuição requer autorização do titular e não inclui pesos do modelo.

The lab ticket and interactive team strategy are synthetic. Real local inference did not meet all acceptance thresholds. The offline benchmark does not authorize live usage. Deployment, licensing and distribution require separate approval. Model weights and infrastructure are excluded.

## Configuration

Confira o ambiente com `make doctor` e inicie o laboratório por `make demo`. Para a inferência local separada, configure o nome e o digest do modelo antes de executar `make demo-real`.

Use `make doctor` and `make demo` from a prepared checkout for loopback operation. For an isolated second installation set `AF_LAB_INSTANCE=second` throughout. The optional `make demo-real` reads an installed model name and its reviewed digest. External settings are described in docs/operations/external-runtime.md. Never put credentials in these notes.

## Artifacts

Verifique o manifesto assinado, a revisão, a procedência, os inventários e os checksums antes de usar qualquer anexo.

Expected files for an approved distribution. Verify the signed manifest and checksums against the exact revision.

- `SHA256SUMS`
- `agentforge.tgz`
- `api.cdx.json`
- `migrate.cdx.json`
- `provenance.json`
- `release-manifest.json`
- `web.cdx.json`
- `worker.cdx.json`
