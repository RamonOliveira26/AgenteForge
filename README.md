# AgentForge

[Português do Brasil](README.pt-BR.md) · [Five-minute demo](docs/project/demo-incident.md) · [API](docs/api/README.md) · [Operations](docs/operations/readiness.md)

A queue starts growing after a deployment. Is the deployment responsible, or are two unrelated events happening at once? AgentForge lets an operator investigate synthetic incidents, follow a finding back to its sources, compare two strategies and ask a second person to approve a simulated ticket.

![Synthetic incident in the local operator console](docs/project/console.png)

## Run locally

Use Python 3.12, uv 0.14.0, Node 24.24.0, pnpm 11.25.0, GNU Make, Git and Docker with Compose v2. On Windows, run inside WSL2 with Docker Desktop integration and the toolchain installed in the distribution. Keep the lab on loopback. Use synthetic data only.

For a second checkout on the same Docker host, set `AF_LAB_INSTANCE=second` for every command, including shutdown. Stop the first demo to free the ports. Each instance has its own volumes and credentials.

See the [interview walkthrough](docs/project/interview.md). Run `make demo-real` for a separate local model call after pinning its name and digest. The browser demo uses synthetic rules.

```sh
make demo
pnpm --dir apps/web dev
```

Open [the console](http://127.0.0.1:5173), choose English and sign in as `operator`. Use the locally generated password for that user in `.agentforge/identity/forge-realm.json`. Keep the file private. Investigate INC-001 and follow the cited evidence. Try INC-002 to see how the system handles insufficient evidence. Stop Vite with Ctrl+C and run `make down` to preserve the volumes.

## How a run works

1. The React console starts a session through Keycloak. The API checks the workspace and permission before admitting a run against a published workflow version.
2. PostgreSQL stores state, approvals and the audit trail. Redis handles dispatch. A worker reads scoped evidence and checkpoints progress. The console follows updates over server-sent events.
3. The single strategy produces a diagnosis. The multi strategy delegates evidence selection to specialists. Both run under explicit budgets. A separate authorization step gates the ticket simulator.

Read the [architecture](docs/adr/001-system.md), [execution contract](docs/project/execution.md), [approval rules](docs/project/approval.md) and [release decision](docs/adr/002-release.md).

## What the lab measured

| Experiment | Observation |
| --- | --- |
| [Deterministic load](docs/operations/load.md) | 25 concurrent users. p95 read 98 ms, admission 177 ms and completion 2.683 s. |
| [Local Llama 3.2 1B](docs/project/benchmark.md) | 60 reserved cases, three repeats per strategy. Cause accuracy rose from 50% to 92.5%. Citation precision stayed below 95% and neither strategy met the abstention target. |
| [Restoration](docs/operations/restore.md) | The isolated recovery exercise measured recovery time and loss of recent state. The destination needs its own drill. |

Local inference failed the release criteria. The default demo uses deterministic rules. It requires no paid API key. [Usage estimates](docs/project/usage.md) exclude unpriced electricity and infrastructure. These results describe a lab run. Production availability and an externally approved release remain unverified.

## Verify and contribute

From the project root, run `make doctor` for prerequisites, `make check` for types, tests and client build, `make demo-incident` for an isolated approval journey, and `make benchmark-agents` for the deterministic benchmark. Stop the demo before integration checks. See [CI](docs/operations/ci.md), [local inference](docs/project/ollama.md) and [cluster requirements](docs/operations/cluster.md).

Review [component inventory and licensing](docs/operations/supply.md) before redistribution. No project distribution license has been selected. Model weights are installed separately under their own terms.

[Contributing](CONTRIBUTING.md) · [Support](SUPPORT.md) · [Security](SECURITY.md) · [Conduct](CODE_OF_CONDUCT.md)
