# AgentForge · v1.0.0

## Escopo

Uma operadora da Aurora investiga uma fila com dados fictícios. Ela escolhe uma
versão publicada, compara um agente com uma equipe e confere fontes e custo.
Uma segunda pessoa decide se autoriza o reprocessamento em um simulador.
Uma administradora gerencia acessos e limites. Um auditor confere o histórico.
Boreal tem seus próprios dados e permissões.

A primeira versão exclui acesso arbitrário à rede, terminal ou SQL por agentes,
dados de clientes, remediação real e armazenamento de raciocínio privado.
O laboratório deve funcionar sem serviços pagos.

## Scope

An Aurora operator investigates a fictional queue, chooses a published workflow,
compares single and multi-agent results, and checks evidence and cost.
A separate approver controls simulated reprocessing. Administrators manage access
and budgets. Auditors inspect history. Boreal is a separate tenant.
Agents get no shell, arbitrary SQL or unrestricted network. Real remediation,
customer data and private model reasoning are out of scope.

## Inventário externo / External inventory

| Sistema / System | Uso e limite / Purpose and boundary | Prova / Check |
|---|---|---|
| GitHub · RamonOliveira26/AgenteForge | Repositório público inicialmente vazio, envio por etapa / Public, initially empty, push per step | SHA remoto / Remote SHA |
| Docker, PostgreSQL, Redis | Laboratório isolado / Isolated lab | Reinício / Restart |
| OIDC, modelo local / Local model | Identidade e inferência reais pendentes / Real identity and inference pending | Login e avaliação / Sign-in and evaluation |
| CI, OCI, Helm | Registro e permissão de publicação pendentes / Registry and publication authority pending | Origem e digest / Provenance and digest |
| Kubernetes, DNS, TLS | Homologação e produção sem destinos autorizados / No authorized staging or production targets | Preflight, smoke |
| Telemetria e backup / Monitoring and backup | Destinos e executor persistente pendentes / Targets and durable runner pending | Alerta, restauração e 24 h / Alert, restore and 24 h |
| Licença e lançamento / License and release | Decisão do titular pendente / Owner decision pending | Revisão antes da publicação / Pre-release review |

Guarde referências locais fora do Git. Não envie credenciais com relatórios.
Keep local references outside Git. Omit credentials from reports.
