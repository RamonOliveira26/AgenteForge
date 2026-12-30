# Campanhas / Release evidence

Use uv run python -m evals.export PASTA após a avaliação reservada.
O exportador recalcula métricas e valida a ordem antes de gravar somente o
agregado em examples/results. A carga privilegiada do laboratório registra
os dois relatórios de referência na Aurora. Nenhum rótulo individual ou
texto do modelo é enviado. O hash da evidência identifica o registro privado.

Run python scripts/check_campaigns.py with ephemeral identities. Only
auditors and administrators can download reports. Publication is an
internal acceptance record requiring permission, full local evaluation
and both strategies above thresholds. Comparison requires compatible
model, mode and dataset. No release, external promotion or runtime
configuration is changed through this interface. Offline measurements
alone do not validate production or replace the deployment gate.
