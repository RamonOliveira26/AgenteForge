# OCI images / Imagens OCI

Run `uv run --no-sync python scripts/check_images.py` with Git, Docker BuildKit and Compose on a Linux container engine. The test selects source files from Git, copies only application inputs to an empty directory, builds each target separately, inspects the image configuration and walks the saved layer archives. Preview builds carry a content hash prefixed with `preview-`. A release build requires an unmodified checkout, verifies file bytes against the commit and embeds the full Git revision. Local Docker image IDs are config hashes. Resolve the registry manifest digest before deployment.

| Target | Process | Health | Shutdown |
| --- | --- | --- | --- |
| api | Uvicorn on 8100 | /healthz, /readyz, /version and X-AgentForge-Revision | SIGTERM, allow active requests 25 s |
| worker | Python consumer | --health checks schema and Redis, heartbeat in lab | SIGTERM, finish current tick |
| web | Go static server on 8080 | /healthz, /readyz, /version with revision | SIGTERM, 25 s grace |
| migrate | One locked schema operation | Successful exit | Job fails on interruption, inspect state before retry |

O processo roda com UID e GID 65532. Apenas `/tmp` é gravável na raiz dos serviços de aplicação. No ensaio, o migrador e a API recebem os incidentes por montagem local somente leitura. Os arquivos de exemplo, dados do usuário, gabaritos e credenciais ficam fora do contexto de build. A interface entrega arquivos estáticos e espera que o ingresso direcione `/api` para o backend na mesma origem. Os endpoints de saúde não garantem que a identidade ou o modelo reais estejam qualificados.

Use the [Docker multi-stage build guide](https://docs.docker.com/build/building/multi-stage/) to review target inheritance. The Python services currently share a locked dependency environment. The isolated web target contains only the server binary, its configuration and the compiled bundle. Private evidence lives under `.agentforge/images/`. A lab migration remains subject to the local profile guard.

No ensaio da etapa 081, a inspeção percorreu 11 camadas da API, 11 do worker, 12 do migrador e 3 da interface. A migração terminou com sucesso. O teste conferiu as revisões servidas, as raízes somente leitura, os IDs dos processos em contêineres sem privilégios e a saída sem encerramento por falta de memória. O ensaio usou a versão de desenvolvimento e uma revisão de prévia.
