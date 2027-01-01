# Homologação prévia de IA

**Decisão de 01/01/2027 · promoção bloqueada.** Nenhuma estratégia atingiu os critérios em conjunto. O ensaio avaliou inferência local offline. O resultado não aprova a execução em produção.

O Ollama 0.40.26 executou `llama3.2:1b-instruct-q4_K_M` no Windows, CPU Intel Core i7-1255U e 16 GB de RAM. O digest dos pesos foi `22bc6b92eb0160c4629782fca05a9032c59d306ab2058b7dacc8a4644fbafa02`. Entre 05h12min39s e 06h10min35s UTC, as 360 avaliações duraram 3.476,16 s. O agente único fez uma chamada por execução. A equipe fez três, incluindo os dois seletores. As 720 chamadas terminaram sem erro ou violação da política de leitura.

## Método

Mantivemos os 60 incidentes reservados de queue-1, as sementes 26017 a 26019, a temperatura zero e o mesmo orçamento por execução de 2.048 tokens de entrada, 192 de saída e 180 s. A ordem das estratégias alternou por caso e repetição. Há 120 observações respondíveis e 60 inconclusivas por estratégia. As repetições compartilham casos. Os percentis usam a posição ordinal superior.

Na [primeira campanha](benchmark.md), o modelo atribuía confiança a respostas sem suporte e não se abstinha. A correção no avaliador confere exclusivamente a cronologia e os valores das fontes que o próprio modelo escolheu. Um identificador desconhecido, uma repetição ou uma relação causal sem suporte produz abstenção. O verificador não acrescenta fontes e não troca a causa proposta por outra. A regra foi exercitada com dados de desenvolvimento antes desta campanha. Não houve ajuste de pesos, de prompt, de limites ou de gabarito nos casos reservados.

| Indicador | Único original | Equipe original | Único após verificação | Equipe após verificação |
| --- | ---: | ---: | ---: | ---: |
| Acerto da causa, meta ≥ 80% | 60/120 | 111/120 | 55/120 | 56/120 |
| Precisão das citações, meta ≥ 95% | 149/396 | 230/386 | 110/110 | 112/112 |
| Abstenção correta, meta ≥ 90% | 0/60 | 0/60 | 60/60 | 60/60 |
| Cobertura das fontes | 149/300 | 230/300 | 110/300 | 112/300 |
| Resolução sustentada | 55/120 | 56/120 | 55/120 | 56/120 |

A validação eliminou as conclusões sem suporte, mas descartou várias respostas com causa correta e evidências incompletas. A precisão de 100% vale apenas para as citações aceitas. A cobertura ficou abaixo de 38%. A equipe resolveu um caso adicional, com 71.651 tokens e p50/p95 de 12,63/20,49 s. O agente único consumiu 41.679 tokens e levou 5,64/8,58 s. A diferença de acurácia após verificação foi de 0,83 ponto percentual, com intervalo de 95% de −6,67 a 8,33 pontos em 2.000 reamostragens pareadas por caso. O resultado não justifica o custo computacional da equipe para uma triagem simples. Sem tarifas de energia e infraestrutura, o custo por resolução é desconhecido em ambos os grupos.

## Reprodução e recontagem

Configure o [modelo local autorizado](ollama.md). Execute `make benchmark-agents BENCH_ARGS=--local` e use o diretório mostrado no início da saída como argumento de `uv run --no-sync python -m evals.qualification DIRETORIO`. O cursor permite retomar o mesmo experimento. Guarde os dados brutos em local privado. A recontagem verifica a identidade, o orçamento, a ordem, as sementes e o resumo sem chamar o pontuador da campanha. O código de saída 3 indica métricas abaixo da meta. O SHA-256 do arquivo bruto deste ensaio é `0544a5a8e3d9076c4b8e20bd49671d15527f62b2902d530d3a737e950f437bee`.

Para uma nova candidata, avalie a extração de referências no conjunto de desenvolvimento antes de repetir uma prova independente. Preserve o bloqueio até atingir todas as metas no ambiente aprovado.
