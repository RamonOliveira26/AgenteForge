"""Run the published reference investigator in an explicitly local profile."""

from datetime import UTC, datetime
from decimal import Decimal
from time import monotonic
from uuid import UUID

from apps.api.versions import Content
from packages.core.content import serialize, verify
from packages.core.investigation import Diagnosis, Report, Source
from packages.core.runtime import Settings
from packages.models.base import GenerationError, Provider, Request, Result
from packages.models.deterministic import Deterministic
from packages.models.ollama import Ollama
from packages.models.routing import Candidate, Policy, Router
from packages.storage.budget import dispatch, reserve, settle
from packages.storage.controls import Cancellation, charge, limits_for
from packages.storage.lab import connect
from packages.storage.scope import bind
from packages.storage.usage import Connection, record


def investigate(
    conn: Connection, config: Settings, tenant: UUID, run: UUID, sources: list[Source]
) -> Report:
    row = conn.execute(
        """
        SELECT v.agent_id,v.content,v.digest FROM run_agents r JOIN agent_versions v
        ON r.tenant_id=v.tenant_id AND r.version_id=v.id
        WHERE r.tenant_id=%s AND r.run_id=%s AND NOT EXISTS
        (SELECT 1 FROM disabled_versions WHERE version_id=v.id)
    """,
        (tenant, run),
    ).fetchone()
    if not row:
        raise GenerationError("policy")
    content = Content.model_validate(row["content"])
    if content.digest() != row["digest"] or content.settings.model != "investigator":
        raise GenerationError("policy")
    agent_id = row["agent_id"]
    data=serialize(sources)
    preview = content.prompt.render({"sources": data})
    provider: Provider
    if config.inference == "ollama":
        provider = Ollama(config.local_model, config.local_digest, endpoint=config.ollama_endpoint)
        model = config.local_model
        name = "ollama"
    else:
        provider = Deterministic(seed=17)
        model = "simulation/rules-v1"
        name = "rules"
    task = "investigate"
    option = Candidate(
        name,
        provider,
        model,
        frozenset({tenant}),
        frozenset({task}),
        frozenset({config.profile}),
        frozenset({"json"}),
        0,
        1,
        Decimal(0),
    )
    limits=limits_for(conn,(tenant,run))
    req = Request(
        preview["system"],
        preview["user"],
        content.settings.model,
        monotonic() + limits.remaining(datetime.now(UTC)),
        cancel=Cancellation(config,(tenant,run)),
        limit=content.draft.max_tokens,
        temperature=content.settings.temperature,
    )
    policy = Policy(tenant, task, config.profile, Decimal(0), config.profile)

    def hold(candidate: Candidate, attempt: UUID) -> None:
        with connect(config) as ledger:
            bind(ledger,tenant)
            charge(ledger,(tenant,run),len((req.system+req.user).encode())+req.limit,1,limits)
            reserve(
                ledger,
                tenant,
                run,
                agent_id,
                attempt,
                len((req.system + req.user).encode()) + 256,
                req.limit,
                paid=False,
            )
            dispatch(ledger, attempt)

    def complete(candidate: Candidate, attempt: UUID, result: Result | None) -> None:
        usage = result.done.usage if result else None
        with connect(config) as ledger:
            bind(ledger,tenant)
            record(
                ledger,
                tenant,
                run,
                task,
                name,
                result.done.model if result else model,
                attempt,
                usage,
                None,
            )
            settle(ledger, attempt, usage)

    decision = Router([option]).generate(policy, req, reserve=hold, settle=complete)
    if decision.result.done.finish != "stop":
        raise GenerationError("truncated")
    answer=verify(Diagnosis.model_validate(decision.result.parsed),sources)
    if not set(answer.citations).issubset({s.id for s in sources}):
        raise GenerationError("invalid_json")
    return Report(**answer.model_dump(), mode="simulation" if provider.simulated else "local")
