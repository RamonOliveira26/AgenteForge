# Retomada / Resuming

Na raiz do checkout, execute com Python 3.12. Run from the worktree root.

    python scripts/af doctor
    python scripts/af status
    python scripts/af reconcile
    python scripts/af record 001

O diagnóstico separa dependências atuais das futuras. Portas ocupadas também
podem indicar o laboratório ativo. O registro fica em .agentforge por worktree.
Defina base_sha em base.json como EMPTY ou o SHA completo anterior à série.
Reconcile recupera commits sem recibos, preserva conflitos e mantém provas
ausentes como pendências. Record atualiza uma etapa após verificar as provas.

Doctor separates current and future tools. Busy ports may indicate a running lab.
Each worktree has a private ledger in .agentforge. Set base_sha in base.json
to EMPTY or the full SHA before the series. Reconcile preserves conflicts and
marks missing evidence as pending. Record refreshes a single unique step.
Store sanitized tests.log, check.json (commands, started_at, passed, count,
pending) and push.json (commit, push, ended_at) under evidence/NNN in this directory.
A recovered commit alone does not establish that the tests passed.
