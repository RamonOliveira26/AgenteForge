# Simulador / Simulator

O laboratório usa um serviço sem porta pública em uma rede exclusiva dos
workers. Ele recebe a referência da aprovação e um digest. Preserva a
criação e a compensação de cada ticket em um volume próprio. O serviço
não se conecta a sistemas externos.

The caller must recheck authorization and the pinned action before invoking
the simulator. A lost response triggers receipt lookup. Repeated create
and compensate calls cannot reverse compensation or delete prior records.
