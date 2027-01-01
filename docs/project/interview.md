# Primeiro uso e roteiro de entrevista

## Instalação e diagnóstico

Instale as [ferramentas nas versões indicadas](../../README.pt-BR.md). Em Windows, ative a integração da distribuição WSL2 com o Docker Desktop. Prefira clonar em um diretório Linux da distribuição, como `~/src/agentforge`. Use o mesmo ambiente para Git, Python, uv, Node, pnpm e Docker. Se preferir manter as ferramentas no Windows e usar apenas o GNU Make do Ubuntu, abra o PowerShell na raiz e passe o executável Python no formato WSL, por exemplo `wsl -d Ubuntu -- make PYTHON=/mnt/c/Python312/python.exe demo`. Adapte o caminho ao Python instalado e mantenha o diretório no disco compartilhado. Não compartilhe ambientes virtuais entre sistemas.

1. Rode `make doctor`. Libere 5173 para o console e 18180 para a identidade. A API usa 8100. Se precisar mudar a API, defina `LAB_API_PORT=8110` antes de subir os serviços e `AF_LAB_API=http://127.0.0.1:8110` ao iniciar o Vite. Não altere a origem de login. Não encerre processos alheios.
2. Rode `make demo`. O comando instala dependências fixadas e o Chromium headless, sobe os serviços e executa a investigação autenticada. Em Linux sem bibliotecas do navegador, instale as dependências de sistema do Playwright conforme a política do host. A primeira execução requer rede para pacotes e imagens. O Keycloak pode demorar. A verificação aguarda até oito minutos pelo documento de descoberta. Se falhar, revise `make logs` em privado e repita `make smoke` com o Vite parado.
3. Execute `pnpm --dir apps/web dev` e abra http://127.0.0.1:5173. Use apenas as contas sintéticas do [guia](../../README.pt-BR.md). Para outro clone, configure um valor próprio em `AF_LAB_INSTANCE` antes da primeira inicialização e conserve o mesmo valor para parada e retomada.
4. Encerre o Vite e use `make down`. Os volumes e arquivos privados ficam disponíveis para a próxima execução. `make verify` verifica a primeira fase com ambientes descartáveis. Defina `PHASE` explicitamente para uma verificação cumulativa mais ampla, com os pré-requisitos de [CI](../operations/ci.md).
5. Para uma chamada real, confira a [configuração do Ollama](ollama.md). Fixe `AF_LOCAL_MODEL` e `AF_LOCAL_DIGEST` antes de `make demo-real`. O comando usa o incidente sintético INC-001 no terminal e exibe a resposta bruta com `verified_diagnosis=false`. No ensaio local, o modelo reproduziu os eventos sem identificar a causa. Sem modelo configurado, encerra com diagnóstico. Não instala pesos ou chama serviços pagos.

## Apresentação de cinco minutos

| Tempo | Demonstre | Explique |
| --- | --- | --- |
| 0–1 min | Entre como operador e selecione Aurora. | A sessão identifica o usuário e o banco restringe as linhas à organização ativa. |
| 1–2 min | Investigue INC-001. Abra o relatório e leia as três fontes. | Uma correlação precisa de evidência. O usuário consegue revisar cada conclusão. |
| 2–3 min | Recarregue a página e execute INC-002. | O registro persistido evita perder o resultado. Sem suporte, o sistema deve se abster. |
| 3–4 min | Use o [roteiro de aprovação](demo-incident.md) em duas sessões. | A revisão humana antecede o ticket simulado. Explique a entrega idempotente pela outbox. |
| 4–5 min | Compare os [resultados reais](qualification.md). | O agente único consumiu menos tokens. A equipe resolveu apenas mais um caso com suporte. Explique por que a promoção foi bloqueada. |

## Medição local

Em 01/01/2027 o primeiro `make demo` demorou 250,93 s em um Core i7-1255U, 16 GB de RAM e Docker Desktop, com Make do Ubuntu via WSL2 e Python 3.12.4 do Windows. Cronometramos da instalação ao fim do teste de navegador. O checkout tinha ambientes e caches vazios do uv e pnpm. As imagens do Docker e o navegador já estavam disponíveis no host. O número não estima a duração de uma instalação sem essas camadas.
