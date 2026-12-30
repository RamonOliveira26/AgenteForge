# Execução / Execution

O compilador em packages/core/execution.py transforma uma definição validada
em StateGraph. A entrada e os resultados têm limite de 256 KiB cada.
O redutor ordena por identificador e recusa dois resultados diferentes para a
mesma chave. As junções recebem entradas em ordem de origem. Um ramo cuja
condição falha publica apenas o estado de omissão. O resultado final é obrigatório.

Internal loops can request a retry via _repeat within max_iterations.
Inject a clock for deterministic tests. Use tests/test_execution.py for examples.
See the [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)
for state updates and reducers.
