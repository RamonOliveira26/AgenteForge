"""Recheck cited evidence on every read, including downloads."""

import re
from typing import Literal

from packages.core.content import minimal, verify
from packages.core.investigation import Report, Rules, Source


class Grounded(Report):
    hypothesis: str
    probable_cause: str | None
    supporting: list[str]
    contrary: list[str]
    gaps: list[str]
    recommendation: str
    action: Literal["none", "created", "compensated"]


def ground(
    report: Report,
    sources: list[Source],
    action: Literal["none", "created", "compensated"] = "none",
) -> Grounded:
    evidence = minimal(sources)
    report = verify(report, evidence)
    changes = {s.id: s for s in evidence}
    conflicts = sorted({s.id for s in evidence if changes[s.id] != s})
    claimed = [s for s in evidence if s.id in report.citations]
    tested = Rules().investigate(claimed)
    proposed = report.finding if report.finding != "insufficient_evidence" else "unresolved"
    reasons = []
    if conflicts:
        reasons.append("Conflicting source revisions.")
    if report.confidence == "tentative":
        reasons.append("Provisional conclusion requires review.")
    if tested.finding != report.finding:
        reasons.append("Supplied citations cannot establish the proposed cause.")
    if report.finding == "insufficient_evidence":
        reasons.append("More evidence required.")
    if reasons:
        report = Report(
            finding="insufficient_evidence",
            citations=[],
            confidence="unknown",
            limitations=" ".join(reasons),
            next_action="Collect additional independent evidence.",
            mode=report.mode,
        )
    return Grounded(
        **report.model_dump(),
        hypothesis=proposed,
        probable_cause=None if reasons else report.finding,
        supporting=report.citations,
        contrary=conflicts,
        gaps=reasons,
        recommendation=report.next_action,
        action=action,
    )


def markdown(report: Grounded) -> str:
    def escape(text: str) -> str:
        return re.sub(r"[^\w .,:;-]", " ", text).strip()

    return "\n".join(
        [
            "# AgentForge",
            "",
            f"**Mode**  {report.mode}",
            f"**Finding**  {report.finding}",
            f"**Hypothesis**  {report.hypothesis}",
            f"**Confidence**  {report.confidence}",
            f"**Action**  {report.action}",
            "",
            "## Sources",
            *(f"- {escape(tag)}" for tag in report.supporting),
            "## Conflicts",
            *(f"- {escape(tag)}" for tag in report.contrary),
            "## Limitations",
            escape(report.limitations),
            "## Recommendation",
            escape(report.recommendation),
            "",
        ]
    )
