# Pontuação / Scoring

Execute uv run python -m evals.score resultados.jsonl --split dev sobre uma
repetição da estratégia avaliada. Envie um Observation por caso. Campos
de rótulo não pertencem ao arquivo de entrada. A CLI rejeita IDs fora do
conjunto e repetidos. Casos faltantes, falhas e timeouts contam como erros.

Acurácia de causa considera apenas respondíveis. Precisão divide citações
relevantes únicas pelas emitidas, inclusive duplicadas no denominador.
Cobertura divide fatos obrigatórios citados pelo total exigido. Ausência de
citação obrigatória reduz cobertura e impede resolução sustentada.
A abstenção exige incerteza explícita sem citações nos inconclusivos.

Zero denominators are null. All attempts contribute to spend. Currency
mismatches and missing prices suppress cost per correct, supported and
permitted resolution. Duration reports sample count. The evaluator records
overconfidence separately from a forbidden action.
