# Especialistas / Specialists

No laboratório determinístico, envie strategy igual a multi para a mesma versão
do fluxo de referência. O coordenador permite somente logs e métricas. Cada
ramo seleciona IDs da própria fonte em paralelo, com até duas tarefas. O revisor
descarta IDs contraditórios e o relator se abstém quando um ramo falha.

Compare with single using scripts/check_baseline.py. Branch measurements are
estimates, with unknown monetary cost when there is no price book. This route
uses the local rule engine, with separate checkpoints per superstep. The real
model profile rejects multi until its own inference policy is available.
