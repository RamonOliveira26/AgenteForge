# Inventário e correções / Supply chain

Use `make setup` com Docker local. Instale o [Trivy 0.77.0](https://github.com/aquasecurity/trivy/releases/tag/v0.77.0)
da distribuição oficial. SHA-256 dos arquivos para amd64 usados nesta revisão

| Pacote | SHA-256 |
|---|---|
| Windows ZIP | `a9edb7f1fa8cc1617368dc9012a949448f37e0649f3995028bf15d0915115ceb` |
| Linux tar.gz | `c9504e6ff8184b91e8e7266c84ad8538f76347f1e5488e07cb083855883cd9a6` |

```sh
trivy image --cache-dir .agentforge/trivy --download-db-only --disable-telemetry
docker build -f ops/lab.Dockerfile -t agentforge-lab:dev .
make supply-chain
```

No PowerShell, o último comando equivale a `python scripts/supply.py --trivy CAMINHO`.
O diretório privado .agentforge/supply contém o resumo, as licenças,
os relatórios técnicos por componente e os SBOMs CycloneDX. Restrinja
a leitura. Um achado de segredo pode incluir o trecho original no relatório
bruto. Não publique esses arquivos. A base deve ter menos de 48 horas.

Em 30/12/2026 a base de vulnerabilidades v2 de 07:18:06 UTC apontou
pendências da distribuição usada anteriormente. A imagem de laboratório
agora usa Python 3.12.16 Alpine por digest, atualizações fixas de BusyBox,
SQLite e Kerberos. O uv permanece no estágio de construção. O runtime
dispensa o pip. No ensaio local, 227 pacotes dos locks e 110 da imagem
não tiveram alertas de vulnerabilidades ou segredos. A prova de retenção
também passou com a nova imagem.

The scan checks Git inputs, both locks including development dependencies
and the local application image by immutable ID. It verifies pinned references
to lab infrastructure separately. Those infrastructure images and future
deployment images require their own scans before use outside this lab.
The owner must review distribution terms and choose the project license.
The inventory includes MPL, GPL and LGPL components. License classifications
are distinct from vulnerability findings.

Treat missing tools, stale databases and incomplete inventories as blocked.
Secret findings always fail. High, critical or unknown severity findings
block pending review. Medium and low findings remain visible. Document a
confirmed non-applicable advisory in ops/supply-reviews.json with key
`component|package|installed-version|advisory`, decision `not_affected`,
owner, reason, reviewed and expires in ISO date format. Never accept an
exploitability exception solely because a fix is unavailable. Test fixtures
exercise the denial, expiry and missing tool paths.
