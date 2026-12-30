# Ferramentas / Tools

Administradores registram versões por POST /api/v1/tools. O servidor gera
os esquemas e a política a partir de uma lista limitada de operações. A
publicação fixa a versão e a revogação é imediata mesmo para fluxos antigos.

Resolve the pinned tool at each boundary. The effective scope is the
intersection of the operator, organization, agent and tool policies. A
simulated mutation additionally requires a separate approval. A later
registration never changes a previous workflow's pin.
