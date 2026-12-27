"""Deterministic checks on everything an agent proposes."""
from __future__ import annotations

from .knowledge import fleet, sections
from .models import UNKNOWN, Action, Diagnosis, Plan, Triage, Violation


def _flat(text: str) -> str:
    return " ".join(text.lower().split())


def check_diagnosis(d: Diagnosis, triage: Triage) -> list[Violation]:
    out = []

    def fail(code: str, detail: str) -> None:
        out.append(Violation(code=code, detail=detail, retry_node="diagnose"))

    phantom = set(d.evidence) - {a.id for a in triage.alerts}
    if phantom:
        fail("EVIDENCE_NOT_OBSERVED", f"alerts not in this incident: {sorted(phantom)}")
    if d.root_cause == UNKNOWN:
        return out  # abstaining is valid; the graph sends it to a person
    if not d.evidence:
        fail("EVIDENCE_MISSING", "name at least one alert that supports the cause")
    if not d.section_id or not d.quote:
        fail("CITATION_MISSING", "a cause needs a manual section and an exact quote")
        return out
    section = sections().get(d.section_id)
    if section is None:
        fail("CITATION_UNKNOWN", f"section {d.section_id} does not exist")
        return out
    if section.fault != d.root_cause:
        fail("CITATION_MISMATCH", f"section {section.id} describes {section.fault}, not {d.root_cause}")
    if len(d.quote.split()) < 5 or _flat(d.quote) not in _flat(section.body):
        fail("QUOTE_NOT_IN_SOURCE", f"copy at least five consecutive words from section {section.id}")
    return out


def check_plan(p: Plan, allowed: list[Action]) -> list[Violation]:
    out = []
    if p.action not in allowed:
        detail = f"{p.action} is not allowed here; allowed: {[str(a) for a in allowed]}"
        out.append(Violation(code="ACTION_OUTSIDE_POLICY", detail=detail, retry_node="assess_risk"))
    if p.depot_id is not None and p.depot_id not in fleet()["depots"]:
        out.append(Violation(code="DEPOT_UNKNOWN", detail=f"no depot {p.depot_id}", retry_node="assess_risk"))
    return out
