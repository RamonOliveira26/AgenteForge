# HTTPS and isolation / HTTPS e isolamento

O ensaio desativa o pacote automático de ingresso do K3s e instala [Traefik](https://doc.traefik.io/traefik/reference/install-configuration/providers/kubernetes/kubernetes-ingress/) por digest. A conta do controlador lê os objetos de aplicação apenas no namespace temporário `forge`. A leitura global limita-se a nós e classes de ingresso. O serviço é interno. O cliente usa encaminhamento em loopback sem abrir uma porta externa. O processo registra separadamente a preparação do controlador e a conferência do certificado. O manifesto de laboratório não deve ser aplicado em um cluster compartilhado.

Run `uv run --no-sync python scripts/check_edge.py` after the [cluster prerequisites](cluster.md). The command owns a disposable K3s cluster with [Traefik and the embedded network policy controller](https://docs.k3s.io/networking/networking-services). The client forwards the controller's secure entry point to loopback, verifies the temporary CA and hostname, checks the served certificate fingerprint, rotates the Secret and waits for the replacement fingerprint. No trust is added to the operating system. The private issuer and TLS key are not published.

No perfil local, a rota `https://forge.invalid/api` usa a API e o restante segue para o servidor estático. O teste cria uma sessão sintética autorizada, suspende o worker, inicia uma investigação pela API HTTPS e exige três sinais de vida a cada dez segundos no fluxo SSE antes de recuperar o worker. A conclusão passa por nova verificação após a renovação. O ensaio usa a sessão de teste criada diretamente no banco. A federação OIDC tem validação separada.

| Source | Allowed destinations |
| --- | --- |
| Selected ingress controller in its namespace | API 8100 and web 8080 |
| API and worker | DNS, PostgreSQL 5432, Redis 6379 and the specific internal service for each role |
| Migrator | DNS and PostgreSQL |
| Observer | DNS and internal API and worker metrics on 9411 |
| Web | No outbound traffic |

Use dedicated namespaces with administrator-managed workload labels. NetworkPolicies are additive. Review preexisting policies, endpoints and namespace RBAC and verify the controller enforces both directions. Never enable buffering or a proxy idle timeout shorter than the heartbeat interval. Reference certificates via Secret names. Require a matching public HTTPS origin, issuer callback registration and a reviewed egress policy for any additional managed endpoint. The chart's default rules do not grant general internet access.
