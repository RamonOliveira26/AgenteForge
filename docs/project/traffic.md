# Tráfego HTTP / HTTP traffic

O laboratório aceita somente origens de navegador em http://127.0.0.1:5173.
Com OIDC, obtenha o comprovante da sessão por GET /api/v1/csrf antes de enviar
X-CSRF-Token em operações de escrita. A aplicação local usa cookie HttpOnly
SameSite=Lax sobre loopback. O perfil de produção não habilita essas sessões.

The lab accepts fixed-length request bodies up to 64 KiB. Response startup
has a 30-second deadline. Runtime permission checks include Redis quotas per
tenant and actor, up to 60 mutations or 300 reads per 60 seconds. Rate-limited
requests receive 429 with Retry-After. Redis failures prevent protected work.
Health probes do not expose credentials. Forwarded addresses are ignored.
Session proofs are process-local and renewed for each write in the single
lab API. A multi-replica deployment needs shared secret management.
