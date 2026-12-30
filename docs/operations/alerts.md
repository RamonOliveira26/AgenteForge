# Alertas locais / Local alerts

No laboratório, use o complemento ops/alerts.yaml sobre ops/metrics.yaml.
O receptor interno só conserva até cem notificações em memória e não
encaminha mensagens. Verifique primeiro o ambiente e o período. Preserve
as evidências antes de reverter. Um incidente crítico bloqueia promoção.

Proposed SLO for the lab is 99% successful server responses over 30 days.
Error budget is 1% of eligible requests. Count server errors separately from
intentional policy denials. Alert on simultaneous exhaustion rates above
one in 2 and 30 minutes. Missing backup telemetry raises an incident.
No external recipient or backup success is implied.

## QueueStalled

worker · critical

Check worker leases and Redis health before restarting an idempotent consumer.

Confirm recovery by observing a resolved notification and checking the affected service.

## HttpBudget

api · critical

Inspect recent changes and roll back the faulty deployment.

Confirm recovery by observing a resolved notification and checking the affected service.

## ProviderDown

worker · critical

Check provider readiness and circuit state. Keep paid fallback disabled.

Confirm recovery by observing a resolved notification and checking the affected service.

## TokenBudget

worker · warning

Review quotas and measured tokens. Pause admission if necessary.

Confirm recovery by observing a resolved notification and checking the affected service.

## TelemetryUnavailable

telemetry · critical

Inspect the private scrape network and exporter process.

Confirm recovery by observing a resolved notification and checking the affected service.

## BackupFailed

storage · critical

Check backup job and storage. Perform an isolated recovery and block promotion.

Confirm recovery by observing a resolved notification and checking the affected service.
