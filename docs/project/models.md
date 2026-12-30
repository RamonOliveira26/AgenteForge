# Modelos / Providers

O provedor determinístico recebe as fontes sintéticas como lista JSON. A semente
controla a divisão dos fragmentos. A classificação depende da ordem temporal e
dos valores observados. A contagem por caracteres é estimada. CI usa apenas
este perfil local. O perfil de produção rejeita simulações.

Use an absolute monotonic deadline and a cancellation event. Only a terminal
Result completes a stream. Never commit partial JSON or infer zero usage from
missing metadata. Run uv run pytest tests/test_providers.py.
