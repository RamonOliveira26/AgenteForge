# Índice de evidências da versão 1.0.0

O [contrato da candidata](v1.0.0.yaml) fixa os critérios. O [roteiro de revisão](../docs/operations/freeze.md)
explica como conferir o histórico e a árvore. A publicação depende de provas vinculadas à revisão
integrada, ao ambiente, ao modelo, à configuração e ao manifesto assinados. Registre os identificadores
somente após observar os resultados. Mantenha os recibos e os dados de teste em armazenamento restrito.

| Fase | Onde verificar | Prova exigida |
| --- | --- | --- |
| R1 | [CI](../docs/operations/ci.md) | Histórico 001–100, árvore limpa, proteção, cobertura e verificações obrigatórias da revisão integrada |
| R2 | [Artefatos](../docs/operations/artifacts.md) | Digests lidos do registro, procedência, assinaturas, inventários, varredura e reinstalação |
| R3 | [Homologação](../docs/operations/staging.md) | Identidade, isolamento, [qualificação](../docs/project/qualification.md), [carga](../docs/operations/load.md) e [restauração](../docs/operations/restore.md) no alvo aceito |
| R4 | [Readiness](../docs/operations/readiness.md) | Relatórios válidos, orçamento, janela e decisão GO por responsável autorizado |
| R5 | [Promoção](../docs/operations/promotion.md) | Versão anterior, rota, sondas de TLS, versão, identidades e efeitos antes e depois da troca |
| R6 | [Reversão](../docs/operations/rollback.md) | Vigilância desde antes da homologação, recuperação em incidente ou registro de estabilidade |
| R7 | [Notas](notes.md) | Tag anotada, anexos conferidos por download e acesso no escopo autorizado |
| R8 | [Controlador](../docs/operations/release.md) | Observações reais após 5 e 30 minutos, 2 e 24 horas de tráfego integral |

## Evidence scope

The linked runbooks specify the required observations. A lab rehearsal uses disposable resources.
It cannot satisfy a staging or production gate. Use the private release journal to reconcile each operation.
Keep the public tag and release pending until production has been verified. Missing observations stay open.
