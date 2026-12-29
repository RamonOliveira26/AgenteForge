# Convites / Invitations

No laboratório OIDC, a conta admin pode convidar um subject do emissor de
teste para sua organização ativa. Use POST /api/v1/invitations com subject,
roles e minutes. O canal local devolve o token uma única vez. Não compartilhe
o arquivo do realm. Nenhum e-mail é enviado. Um realm gerado antes da conta
admin exige nova configuração de laboratório.

POST /api/v1/invitations/redeem requires an authenticated identity matching the
invited subject. Tokens expire and can be consumed once. The local delivery
adapter returns the token only on issue. No external messages are sent.
Use GET /api/v1/organizations and POST /api/v1/organizations/{id}/select
to change active tenant. PUT /api/v1/members/{id} replaces roles and status
and revokes the target's sessions. Self-edits are refused.

Run python scripts/check_members.py for the disposable database and HTTP checks.
It seeds sessions directly for concurrency tests. The separate Keycloak suite
tests real authentication.
