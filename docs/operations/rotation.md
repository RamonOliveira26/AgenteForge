# Containment and rotation / Contenção e rotação

Run `uv run --no-sync python scripts/check_rotation.py` in an isolated lab. All identities, keys and sessions are synthetic. The exercise never rotates a shared service. Treat the private receipt at `.agentforge/evidence/079/rotation.json` as lab evidence only.

1. Registre o administrador ativo e os trabalhos em execução. Finalize uma investigação e mantenha outra na fila com o worker parado. A função de manutenção `packages.storage.containment.switch` serializa a intervenção por organização com a mesma trava usada pela admissão. O papel da aplicação tem apenas leitura no histórico de intervenções.
2. Suspenda a admissão e a resolução do conector de tickets. A API deve recusar novas admissões com HTTP 503 e a resolução do conector deve falhar. Uma repetição do mesmo comando não duplica o histórico. A pausa não desfaz efeitos já confirmados.
3. Durante a sobreposição, prepare duas referências de inferência fictícias e duas sessões válidas. Troque o ponteiro local de forma atômica e remova o acesso à referência anterior. Invalide a sessão antiga e confirme HTTP 401. Essa prova cobre o resolvedor montado, sem atingir um provedor externo.
4. Com a admissão suspensa, troque a senha do banco e confirme a recusa da conexão pela API antiga. Recrie a API e o worker com a nova configuração. O teste não pressupõe que a troca de senha encerra conexões já abertas.
5. Confira o trabalho pendente, retome ambos os controles e repita a primeira chave de idempotência. Ela deve retornar o mesmo identificador. Uma nova solicitação deve terminar normalmente.

If a handoff fails, keep intake suspended on an actual target until the replacement is verified. Restore the last trusted reference only if still valid, otherwise issue a fresh credential. Verify each consumer, reconcile queued work and compare report counts before resuming. Record another control transition to resume. Preserve prior entries. The lab always attempts to remove the pause during cleanup and then destroys its private project.

## Resultado local de 2026-12-30

O ensaio durou 67,48 s desde o início da verificação até a conferência do simulador. Um segundo usuário aprovou o ticket antes da troca. A operação repetida devolveu o mesmo trabalho. PostgreSQL e SQLite mantiveram o mesmo recibo e o simulador registrou uma criação. Os três relatórios esperados foram gravados, inclusive o que estava na fila. Quatro entradas registraram suspensão e retomada dos dois controles. Não restaram entregas pendentes.
