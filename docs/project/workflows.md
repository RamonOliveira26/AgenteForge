# Fluxos / Workflows

POST /api/v1/workflows registra um rascunho com nome e grafo. A versão
é publicada em /api/v1/workflows/{id}/versions com expected_revision.
Edite a cópia de trabalho por PUT com graph e expected_revision.
As ferramentas precisam estar presentes na revisão do agente. Referências
bloqueadas ou de outra organização são recusadas.

Graphs have a unique entry and finish. The source forwards evidence. Agent nodes
produce diagnoses. Joins combine them for review. Edges support only always,
supported or abstain. Execution bounds are 32 nodes, 96 edges, 3 iterations per
node and 96 total steps. Published graphs are read-only. See tests/test_graph.py
and scripts/check_members.py for executable examples.
