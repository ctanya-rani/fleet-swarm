"""The incident state machine.

triage -> log_only                                             (LOW)
       -> page_now -> diagnose -> assess_risk -> verify        (CRITICAL pages first)
                         ^            ^            |
                         +--- retry --+------------+
verify -> draft -> human_gate -> release
"""
from __future__ import annotations

import operator
import time
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .knowledge import fleet, pick_depot, search, sections
from .models import UNKNOWN, Action, Diagnosis, Event, HumanDecision, Plan, Severity, Triage, Violation, WorkOrder
from .policy import allowed_actions
from .reasoners import Reasoner, ReasonerError, Usage
from .verifier import check_diagnosis, check_plan

MAX_RETRIES = 2


class State(TypedDict, total=False):
    # Plain JSON values only, so a checkpoint can be read by any later version.
    event: dict
    triage: dict
    diagnosis: dict | None
    plan: dict | None
    errors: list[dict]  # reasoner failures from the current pass
    violations: list[dict]
    retries: int
    fallback: bool
    page: str | None
    brief: str | None
    work_order: dict | None
    status: str
    trace: Annotated[list[dict], operator.add]


def _step(node: str, start: float, note: str, usage: Usage = Usage()) -> list[dict]:
    return [{"node": node, "ms": round((time.perf_counter() - start) * 1000, 2), "note": note, **vars(usage)}]


def build_graph(reasoner: Reasoner, checkpointer=None, verify_enabled: bool = True):
    """verify_enabled=False exists only for the ablation in evals.py."""

    def context(s: State):
        event, tri = Event(**s["event"]), Triage(**s["triage"])
        vehicle = fleet()["vehicles"][event.vehicle_id]
        return event, tri, vehicle, allowed_actions(tri, vehicle["in_service"])

    def critique(s: State, node: str) -> list[str]:
        return [f"{v['code']}: {v['detail']}" for v in s.get("violations", []) if v["retry_node"] == node]

    def triage_node(s: State):
        from .triage import triage

        t0 = time.perf_counter()
        result = triage(Event(**s["event"]))
        return {"triage": result.model_dump(mode="json"), "retries": 0, "fallback": False, "violations": [], "errors": [],
                "trace": _step("triage", t0, f"{result.severity}, {len(result.alerts)} alerts, {result.suppressed} readings suppressed")}

    def log_only(s: State):
        return {"status": "logged", "trace": _step("log_only", time.perf_counter(), "no incident opened")}

    def page_now(s: State):
        """Runs before any model call: an alarm never waits for an LLM or an approval."""
        t0 = time.perf_counter()
        event, tri, _, allowed = context(s)
        what = "; ".join(a.text for a in tri.alerts if a.severity == Severity.CRITICAL)
        return {"page": f"[{tri.severity}] {event.vehicle_id}: {what}. Do now: {allowed[0]}.", "trace": _step("page_now", t0, "operator paged")}

    def diagnose(s: State):
        t0 = time.perf_counter()
        event, tri, _, _ = context(s)
        # A retry reads more of the manual, not the same passages again.
        passages = search(" ".join(a.text for a in tri.alerts), k=4 + 4 * s["retries"])
        try:
            d, usage = reasoner.diagnose(event, tri, passages, critique(s, "diagnose"))
            return {"diagnosis": d.model_dump(mode="json"), "errors": [], "trace": _step("diagnose", t0, f"{d.root_cause} (section {d.section_id})", usage)}
        except ReasonerError as e:
            err = Violation(code="REASONER_ERROR", detail=str(e), retry_node="diagnose")
            return {"diagnosis": None, "errors": [err.model_dump()], "trace": _step("diagnose", t0, f"error: {e}", e.usage)}

    def assess_risk(s: State):
        t0 = time.perf_counter()
        event, tri, vehicle, allowed = context(s)
        if s["diagnosis"] is None:
            return {"plan": None, "trace": _step("assess_risk", t0, "skipped: no diagnosis")}
        d = Diagnosis(**s["diagnosis"])
        section = sections().get(d.section_id or "")
        part = section.part if section else None
        options = {k: {**v, "stock": v["stock"].get(part, 0)} for k, v in fleet()["depots"].items()}
        try:
            p, usage = reasoner.plan(event, tri, d, {**vehicle, "depots": options}, allowed, critique(s, "assess_risk"))
            return {"plan": p.model_dump(mode="json"), "errors": [], "trace": _step("assess_risk", t0, str(p.action), usage)}
        except ReasonerError as e:
            err = Violation(code="REASONER_ERROR", detail=str(e), retry_node="assess_risk")
            return {"plan": None, "errors": [err.model_dump()], "trace": _step("assess_risk", t0, f"error: {e}", e.usage)}

    def verify(s: State):
        t0 = time.perf_counter()
        _, tri, _, allowed = context(s)
        found, usage = [Violation(**e) for e in s["errors"]], Usage()
        d = Diagnosis(**s["diagnosis"]) if s["diagnosis"] else None
        p = Plan(**s["plan"]) if s["plan"] else None
        if verify_enabled:
            found += check_diagnosis(d, tri) if d else []
            found += check_plan(p, allowed) if p else []
            if d and d.root_cause != UNKNOWN and not found:  # pay for the judge only once the free checks pass
                try:
                    j, usage = reasoner.judge(tri, d, sections()[d.section_id])
                    if j and not j.supported:
                        found.append(Violation(code="NOT_SUPPORTED", detail=j.critique, retry_node="diagnose"))
                except ReasonerError as e:
                    usage = e.usage
                    found.append(Violation(code="REASONER_ERROR", detail=str(e), retry_node="diagnose"))
        out: dict = {"violations": [v.model_dump() for v in found]}
        note = ", ".join(v.code for v in found) or "pass"
        if found and s["retries"] >= MAX_RETRIES:
            # Out of retries. Drop what failed, keep the vehicle safe, hand over to a person.
            note += " -> safe fallback"
            out["fallback"] = True
            if d is None or any(v.retry_node == "diagnose" for v in found):
                out["diagnosis"] = Diagnosis(root_cause=UNKNOWN, section_id=None, quote=None, evidence=[], confidence=0,
                                             reasoning="No verified diagnosis.").model_dump(mode="json")
            if p is None or any(v.retry_node == "assess_risk" for v in found):
                out["plan"] = Plan(action=allowed[0], depot_id=pick_depot(s["event"]["vehicle_id"]), rationale="Policy default.").model_dump(mode="json")
        elif found:
            out["retries"] = s["retries"] + 1
        return {**out, "trace": _step("verify", t0, note, usage)}

    def after_verify(s: State) -> str:
        if not s["violations"] or s["fallback"]:
            return "draft"
        return "diagnose" if any(v["retry_node"] == "diagnose" for v in s["violations"]) else "assess_risk"

    def draft(s: State):
        """Templates, not an LLM: every value is already verified and typed."""
        t0 = time.perf_counter()
        event, tri, _, _ = context(s)
        d, p = Diagnosis(**s["diagnosis"]), Plan(**s["plan"])
        section = sections().get(d.section_id or "")
        part = section.part if section else None
        stock = fleet()["depots"].get(p.depot_id, {}).get("stock", {})
        order = WorkOrder(
            incident_id=event.incident_id, vehicle_id=event.vehicle_id, severity=tri.severity, action=p.action,
            root_cause=d.root_cause, manual_section=d.section_id, depot_id=p.depot_id, part_id=part,
            part_in_stock=bool(part and stock.get(part)), alerts=[a.id for a in tri.alerts],
        )
        holders = ", ".join(k for k, v in fleet()["depots"].items() if v["stock"].get(part))
        where = f"{part}, in stock at {holders or 'no depot'}" if part else "n/a"
        brief = "\n".join([
            f"{tri.severity} {event.vehicle_id} ({event.incident_id})",
            f"Action: {p.action}",
            f"Cause: {d.root_cause}" + (f', manual {d.section_id}: "{d.quote}"' if section else ". No verified cause, needs a technician."),
            f"Alerts: {'; '.join(a.text for a in tri.alerts)}",
            f"Depot: {p.depot_id or 'none chosen'}. Part: {where}",
        ])
        human = tri.severity == Severity.CRITICAL or s["fallback"] or d.root_cause == UNKNOWN
        return {"work_order": order.model_dump(mode="json"), "brief": brief, "status": "awaiting_human" if human else "ready", "trace": _step("draft", t0, "brief and work order")}

    def human_gate(s: State):
        decision = HumanDecision(**interrupt({"brief": s["brief"], "work_order": s["work_order"]}))
        t0 = time.perf_counter()
        order = WorkOrder(**s["work_order"])
        order.approved_by = decision.approver
        if decision.decision == "override":
            *_, allowed = context(s)
            order.action, order.override_reason = decision.action, decision.reason
            order.policy_exception = decision.action not in allowed
        return {"work_order": order.model_dump(mode="json"), "trace": _step("human_gate", t0, f"{decision.decision} by {decision.approver}")}

    def release(s: State):
        return {"status": "released", "trace": _step("release", time.perf_counter(), s["work_order"]["action"])}

    g = StateGraph(State)
    for name, fn in [("triage", triage_node), ("log_only", log_only), ("page_now", page_now), ("diagnose", diagnose), ("assess_risk", assess_risk),
                     ("verify", verify), ("draft", draft), ("human_gate", human_gate), ("release", release)]:
        g.add_node(name, fn)
    g.add_edge(START, "triage")
    route = {Severity.LOW: "log_only", Severity.DEGRADED: "diagnose", Severity.CRITICAL: "page_now"}
    g.add_conditional_edges("triage", lambda s: route[s["triage"]["severity"]], list(route.values()))
    g.add_edge("log_only", END)
    g.add_edge("page_now", "diagnose")
    g.add_edge("diagnose", "assess_risk")
    g.add_edge("assess_risk", "verify")
    g.add_conditional_edges("verify", after_verify, ["diagnose", "assess_risk", "draft"])
    g.add_conditional_edges("draft", lambda s: "human_gate" if s["status"] == "awaiting_human" else "release", ["human_gate", "release"])
    g.add_edge("human_gate", "release")
    g.add_edge("release", END)
    return g.compile(checkpointer=checkpointer)


def _config(incident_id: str) -> dict:
    return {"configurable": {"thread_id": incident_id}}


def open_incident(graph, event: Event) -> dict:
    if graph.checkpointer and graph.get_state(_config(event.incident_id)).values:
        raise ValueError(f"{event.incident_id} already exists")
    return graph.invoke({"event": event.model_dump(mode="json")}, _config(event.incident_id))


def decide(graph, incident_id: str, decision: HumanDecision) -> dict:
    """Validated before the graph resumes, so a bad request leaves the incident waiting."""
    if "human_gate" not in graph.get_state(_config(incident_id)).next:
        raise ValueError(f"{incident_id} is not waiting for a decision")
    return graph.invoke(Command(resume=decision.model_dump(mode="json")), _config(incident_id))
