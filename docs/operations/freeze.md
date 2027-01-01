# Revisão da candidata

A série do AgentForge parte de um repositório vazio. Use um clone com histórico completo.
Para revisar a alteração 099, prepare apenas os arquivos da etapa no índice e execute

```sh
python scripts/af history --through 098 --candidate
make release-check THROUGH=098 CANDIDATE=--candidate STEP=099
```

Para a 100, use `THROUGH=099` e `STEP=100`. Confira a árvore registrada no recibo privado
`.agentforge/release-check.json` contra a árvore do commit. Antes do envio, investigue
qualquer divergência, inclusive saída gerada ou arquivo novo fora do índice.
Depois do commit 099, confira `python scripts/af history --through 099`.
Na revisão final limpa, execute `make release-check STEP=100` e `make verify PHASE=10`.
Confira também a cobertura no CI. A revisão local não autoriza publicar.

## Release review

Use full history from the empty root. The history check counts one ordered trailer
per non-empty implementation commit and ignores unlabelled administrative merges.
The candidate check binds the staged changes to a tree. The final check requires a
clean checkout. Review [qualification](../project/qualification.md), CI results and
[release notes](../../release/notes.md) separately. The plan has no external effects.
Keep receipts in restricted storage. A missing permission or failed launch criterion
blocks promotion even if the source review passes.
