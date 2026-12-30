# Provedor externo / Hosted inference

Nenhum destino externo vem habilitado. A configuração de servidor exige permissão
explícita, origem HTTPS exata, região aprovada, versão fixa de modelo e credencial
proveniente de referência protegida. Confira o contrato de residência do fornecedor
antes de incluir a região. A aplicação não infere localização pelo domínio.
Não configure tráfego pago sem preço e teto validados.

The optional adapter targets [Chat Completions v1](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create).
Use an exact model version with streaming, usage reports and completion token limits.
JSON is opt-in. Temperature is omitted. Redirects and environment proxies are disabled.
A complete stream needs a finish reason and the final marker. The local contract server
uses a synthetic bearer value on loopback only. No remote model has been certified.
