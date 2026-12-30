# Readiness / Prontidão

`make readiness` reads a JSON array of signed results from the path in `AF_GATE_REPORT`. Configure `AF_GATE_ENV` (lab, staging or production), `AF_GATE_SHA` (40 lowercase hexadecimal characters), `AF_GATE_DIGEST` (manifest SHA-256 without prefix) and `AF_GATE_TRUST` (trusted Ed25519 public key in hex) independently of the report. The verifier has no signing key. Configure the trust anchor outside the submitted revision in a protected environment. Test signers are disposable.

A equipe responsável pela revisão confirma a origem e o hash do relatório bruto, as contagens, a configuração do experimento e a correspondência com a revisão antes de assinar. O verificador local valida o resumo assinado. Ele não busca os relatórios brutos. O contrato `Evidence` e o mapa `RULES` em `packages/core/readiness.py` definem métricas, unidades e limites. A assinatura cobre os bytes de `payload(evidence)`, JSON em UTF-8 com chaves ordenadas, incluindo `report_sha256`. Cada item requer o escopo `agentforge/<environment>`, a versão de teste `gate-1`, datas com fuso e validade de até 24 horas. Não misture resultados de campanhas, digests ou ambientes.

| Decision | Meaning | Process exit |
| --- | --- | --- |
| PASS | All applicable requirements were met | 0 |
| FAIL | A measured limit failed | 1 |
| BLOCKED | Missing, expired, untrusted, incomplete or mismatched evidence | 2 |
| NOT_APPLICABLE | Only the external deployment check in a lab without that check | per check |

Repeat the full suite on the frozen revision, covering CI, core coverage, permissions, tenant isolation, action uniqueness, deterministic results, image and dependency scans, reserved real-model runs for each strategy, HTTP load, completion, worker recovery and isolated restore. Bind reports to the final manifest. Verify the actual environment, rollback, TLS, identity and incident status on the authorized target before any traffic promotion. Do not transfer the lab exception to staging or production.

O conjunto sintético dos testes cobre a aprovação completa e as recusas. A execução local sem material de confiança deve retornar BLOCKED. Uma suíte verde não assina resultados. As referências históricas de qualidade do Llama ficam abaixo das metas de precisão de fontes e abstenção, e não autorizam promoção.
