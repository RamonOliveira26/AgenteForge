# Login OIDC local / Local OIDC sign-in

Na raiz, execute `make identity` e depois `pnpm --dir apps/web dev`.
Abra http://127.0.0.1:5173 e clique em Entrar. O Keycloak escuta apenas em
127.0.0.1:18180. Consulte as contas sintéticas no arquivo privado
.agentforge/identity/forge-realm.json. Não compartilhe esse arquivo.
Sair revoga a sessão da aplicação para todas as abas. Um novo login solicita
credenciais. Encerre com `make down`.

From the root run `make identity` and `pnpm --dir apps/web dev`. Use the
loopback URL above and choose Sign in. The private realm file holds generated
lab credentials. Sign out invalidates the application session across tabs.
New sign-ins prompt for credentials. Use `make down` before switching profiles.

The browser receives a short-lived flow cookie and an opaque HttpOnly session
handle. PostgreSQL stores a hash of the handle and a 30-minute expiry. Codes
are exchanged by the API with PKCE. Only the fixed loopback callback is allowed.
This HTTP setup is strictly local. No production OIDC configuration is enabled.
The separate plain lab profile remains unauthenticated for the original demo.

Use `python scripts/check_identity.py` to test login against an isolated
Keycloak realm, rejection of an expired session, and logout in two tabs.
Ports 5173 and 18180 must be free.
