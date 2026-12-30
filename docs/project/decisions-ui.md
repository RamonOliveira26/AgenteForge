# Fila de revisão / Review queue

Abra /approvals em uma sessão distinta do solicitante. Revise o incidente,
as fontes, a operação simulada e o prazo da API antes de justificar uma
decisão. A consulta descarta pedidos que expiraram, foram cancelados ou já
receberam uma decisão. As permissões são verificadas novamente pelo servidor.

Run python scripts/check_decisions.py for concurrent browser decisions.
The isolated API suite scripts/check_approval.py also covers expiry and
changes in authorization while the worker is stopped.
