# Contrato / Contract

Execute `uv run python -m scripts.schema` e revise o diff de openapi.json.
A opção `--check` detecta divergências. Os modelos de incidentes, execuções e
eventos entram no documento quando as rotas correspondentes estiverem disponíveis.
Use datas UTC e cursores opacos. A ordem crescente usa a sequência por execução.
Erros omitem o corpo recebido e retornam X-Correlation-ID.

Generate with `uv run python -m scripts.schema`. Review the diff and use
`--check` to detect drift. Incident, run and event schemas enter the document
with their routes. Use UTC timestamps and opaque per-run cursors ordered by event
sequence. Errors omit the submitted payload and return X-Correlation-ID.
