# AgentForge

[English](README.md) · [Demonstração de cinco minutos](docs/project/demo-incident.md) · [API](docs/api/README.md) · [Operação](docs/operations/readiness.md)

Uma fila começa a crescer após uma implantação. A mudança provocou o problema ou os dois eventos apenas coincidiram? Com o AgentForge, o operador investiga incidentes fictícios, confere as fontes de cada conclusão e compara estratégias. Uma segunda pessoa pode decidir se autoriza a abertura de um ticket simulado.

![Incidente sintético no console local](docs/project/console.png)

## Primeira execução

Use Python 3.12, uv 0.14.0, Node 24.24.0, pnpm 11.25.0, GNU Make, Git e Docker com Compose v2. No Windows, instale as ferramentas na distribuição WSL2 com integração do Docker Desktop. Mantenha o acesso local e use apenas dados sintéticos.

Para outro clone no mesmo Docker, defina `AF_LAB_INSTANCE=second` em todos os comandos, inclusive no encerramento. Pare a primeira demonstração para liberar as portas. Cada instância tem volumes e credenciais próprios.

Consulte o [roteiro de apresentação](docs/project/interview.md). Use `make demo-real` para uma chamada separada ao modelo local após fixar nome e digest. A demonstração no navegador usa regras sintéticas.

```sh
make demo
pnpm --dir apps/web dev
```

Abra o [console](http://127.0.0.1:5173) e entre como `operator`. Consulte a senha gerada para essa conta em `.agentforge/identity/forge-realm.json`. Mantenha o arquivo privado. Investigue INC-001 e confira as fontes citadas. Em INC-002, observe o que acontece quando faltam evidências. Encerre o Vite com Ctrl+C e execute `make down` para preservar os volumes.

## Como funciona

1. O usuário inicia uma sessão pelo Keycloak. A API confere o espaço de trabalho e as permissões antes de aceitar uma investigação com uma versão publicada do fluxo.
2. O PostgreSQL guarda o estado, as aprovações e a trilha de auditoria. O Redis distribui as tarefas. Um worker consulta as fontes permitidas e registra pontos de retomada. O console recebe atualizações por SSE.
3. Na estratégia individual, um agente faz o diagnóstico. Na estratégia com especialistas, eles selecionam as evidências para revisão. As duas respeitam orçamentos explícitos. O simulador de tickets só recebe ações autorizadas.

Consulte a [arquitetura](docs/adr/001-system.md), o [contrato de execução](docs/project/execution.md), as [aprovações](docs/project/approval.md) e a [decisão de publicação](docs/adr/002-release.md).

## Resultados de laboratório

| Ensaio | Observação |
| --- | --- |
| [Carga determinística](docs/operations/load.md) | 25 usuários simultâneos. No percentil 95, a leitura levou 98 ms, a admissão 177 ms e a conclusão 2,683 s. |
| [Llama 3.2 1B local](docs/project/benchmark.md) | 60 casos reservados, três repetições por estratégia. A acurácia de causa passou de 50% para 92,5%. A precisão de citações ficou abaixo de 95% e as duas estratégias falharam na meta de abstenção. |
| [Restauração](docs/operations/restore.md) | O ensaio isolado mediu tempo de recuperação e perda de dados recentes. Cada destino precisa repetir o exercício. |

O modelo local ficou abaixo dos critérios de lançamento. A demonstração padrão usa regras determinísticas e dispensa chave de API paga. A [estimativa de uso](docs/project/usage.md) não cobre energia ou infraestrutura sem preço informado. A disponibilidade em produção e a publicação externa permanecem sem comprovação.

## Verificação e contribuição

Na raiz, rode `make doctor` para conferir pré-requisitos, `make check` para tipos, testes e build, `make demo-incident` para o fluxo isolado de aprovação e `make benchmark-agents` para comparar estratégias em simulação. Encerre a demonstração antes dos testes de integração. Veja [CI](docs/operations/ci.md), [inferência local](docs/project/ollama.md) e [requisitos do cluster](docs/operations/cluster.md).

Revise o [inventário de componentes e licenças](docs/operations/supply.md) antes de redistribuir. O titular ainda não definiu uma licença de distribuição do projeto. Os pesos dos modelos têm termos próprios e instalação separada.

[Contribuição](CONTRIBUTING.md) · [Suporte](SUPPORT.md) · [Segurança](SECURITY.md) · [Conduta](CODE_OF_CONDUCT.md)