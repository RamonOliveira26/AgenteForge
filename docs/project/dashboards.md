# Painéis / Operator views

Combine o perfil de métricas com ops/dashboards.yaml e defina GRAFANA_LAB_FILE
como caminho absoluto de arquivo privado com senha descartável de operador.
Consulte a porta associada a 3000 no projeto local. Login operator. Somente
acesso administrativo, sem acesso anônimo, gravação de painéis ou cadastro.
Os atalhos mantêm período e ambiente entre os quatro painéis.

Run python scripts/check_dashboards.py in an isolated lab. It provisions
four immutable views, checks anonymous denial, runs an inconclusive
investigation and sends each panel query to the protected datasource.
Rate quantiles require multiple scrapes. Empty panels do not imply zero.
Abstention is a runtime signal, independent from labeled accuracy.
No tenant ID or run reference belongs in dashboard variables or links.
