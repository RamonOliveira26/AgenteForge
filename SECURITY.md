# Security / Segurança

Keep the lab bound to loopback. Use synthetic data and separate credentials per environment. Review the [trust boundary](docs/project/trust-boundary.md) and [rotation procedure](docs/operations/rotation.md). Only the current development tree is under evaluation. There is no supported production release yet.

Use GitHub's private vulnerability reporting option under Security if the repository offers it. Otherwise ask the owner for a private channel, sharing no technical details in public. Include the affected revision, role, impact and a minimal synthetic reproduction privately. Do not send credentials or customer data.

Ao suspeitar de vazamento, suspenda a ação, preserve horários e identificadores expurgados e avise o operador responsável em canal privado. Revogue as credenciais afetadas, confira os acessos e valide o isolamento antes de liberar o serviço. Nunca teste contra terceiros sem autorização.