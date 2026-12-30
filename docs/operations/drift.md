# Desvios de operação / Drift review

Use uv run python -m evals.monitor arquivo.jsonl com Window por linha.
A primeira janela é a referência. Use períodos absolutos de igual duração
para o mesmo ambiente, estratégia, modelo e revisão. A saída recompõe
o histórico e não envia notificações. Substitua a visão anterior ao
reprocessar o mesmo intervalo. Não some os históricos.

Exija ao menos 30 observações por intervalo. Um alerta abre após dois
intervalos consecutivos acima do limiar e fecha no primeiro intervalo
válido normal. Dados insuficientes não encerram incidentes. Confira
aumento de custo por execução acima de 20%, queda de sustentação ou
acerto de 10 pontos percentuais e distância de variação total de 0,20
entre histogramas. Preços precisam da mesma moeda.

Only labeled windows with identical dataset version and 30 labeled
observations per interval contribute to accuracy. Other signals are
observational. Inspect changes in mix, price and tool availability before
attributing a cause. No deployment or model switch is performed.
