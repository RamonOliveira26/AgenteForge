# Prompts

POST /api/v1/prompts cria uma versão. Comece com expected_revision igual a zero.
Use GET /api/v1/prompts?parameter=case para localizar versões que usam o parâmetro.
O nome é estável e cada versão possui ID próprio. A aplicação tem acesso de leitura
e inserção. POST /api/v1/prompts/{id}/preview recebe somente os dados tipados.

```json
{"name":"queue","expected_revision":0,"definition":{"system":"Describe only the evidence.","template":"Case {{case}}","parameters":{"case":"text"},"example":{"case":"INC-001"},"output":"json"}}
```

Keep trusted instructions in the static system field. Substitution serializes
each input as JSON once in the user message. Expressions are never evaluated.
Treat the result as untrusted even after quoting. Compare definitions with
GET /api/v1/prompts/{id}/diff?previous={older_id}. Use synthetic examples only.
