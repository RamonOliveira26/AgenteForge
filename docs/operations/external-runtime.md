# Perfis externos de execução

A instalação do laboratório continua sendo o caminho demonstrado. Os perfis `staging` e `production` exigem configuração própria. Nenhum destino foi habilitado por esta auditoria.

## Identidade e dados

* Use uma origem pública HTTPS e um realm Keycloak exclusivo. O valor `issuer` aprovado no Helm e a chave `issuer` do segredo OIDC precisam coincidir. Registre o cliente público com PKCE e o callback em `/api/v1/auth/callback` nessa origem. Permita que a API resolva o host HTTPS para o serviço de identidade autorizado no namespace. A política de rede restringe a porta a 443.
* Provisione uma chave aleatória de 32 bytes em hexadecimal no campo `key` do segredo de sessão. As réplicas devem compartilhar essa chave. A administração de membros exige uma sessão no emissor configurado. O cadastro inicial de usuários e organizações é externo. Os convites com entrega local permanecem fechados.
* O segredo de execução fornece `database-url` com o papel `forge_app` e `sslmode=verify-full`, além de `redis-url` com `rediss`. Instale a cadeia de confiança antes de testar a conexão. Separe o papel do segredo de migração. O job externo verifica em modo de leitura o esquema 0033 pré-aplicado, as políticas das tabelas críticas, o papel restrito e a ausência das identidades de demonstração. Ele não aplica migrações nem importa fixtures. Uma discrepância interrompe a implantação.
* Cada organização precisa de um fluxo `investigation` na revisão 1 associado a uma versão de agente publicada, incidentes com evidências autorizadas e limites próprios. O worker usa o tenant da tarefa. A API vincula o escopo à sessão. O perfil externo dispensa a seleção de tenant padrão do laboratório.

## Inferência e alcance

O segredo do modelo fornece `AF_LOCAL_MODEL`, `AF_LOCAL_DIGEST` e `AF_OLLAMA_ENDPOINT`. Use o serviço interno `http://ollama:11434` em rede isolada. Restrinja a comunicação aos pods autorizados e verifique a proteção do transporte no destino. O operador deve validar a origem dos pesos e a licença separadamente.

A investigação externa aceita o agente único com modelo fixado. A estratégia com especialistas e modelo real foi medida no avaliador offline. A execução interativa de equipe, o ticket simulado, a aprovação desse ticket e o cenário guiado pertencem ao laboratório. O console consulta as capacidades da sessão e a API valida as restrições novamente na admissão e na retomada.

## Limite da prova

Verifique a [matriz de aceite](../project/acceptance.md) e os [destinos](targets.md). Os testes de contrato inspecionam o redirecionamento, a exigência de sessão, as opções proibidas e a separação dos segredos. O exercício local usa dois tenants sintéticos. Antes de promover, valide o login real, o isolamento, a execução do modelo, o certificado, a restauração e a reversão no destino autorizado. Os resultados anteriores do modelo continuam abaixo dos critérios de lançamento.
