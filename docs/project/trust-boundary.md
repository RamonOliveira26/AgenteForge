# Dados sem autoridade / Untrusted data

Mensagens de sistema e parâmetros de execução vêm da configuração publicada.
O corpo do usuário contém uma lista JSON de fontes sintéticas com campos
permitidos. Um valor textual que solicita outra ferramenta continua sendo dado.
As permissões efetivas são conferidas no servidor a cada operação.

Only allowlisted source fields and types are sent. References must resolve
within the scoped input, and common private fields are removed before
disclosure. The incident simulator never accepts raw generated commands.
