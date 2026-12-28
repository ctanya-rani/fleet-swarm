import json
import sqlite3

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver
from pydantic import ValidationError

from fleet_swarm.evals import evaluate, load_scenarios
from fleet_swarm.graph import build_graph, decide, open_incident
from fleet_swarm.knowledge import sections
from fleet_swarm.models import Action, Dtc, Event, HumanDecision, Sample, Severity
from fleet_swarm.policy import allowed_actions
from fleet_swarm.reasoners import ChaosReasoner, OfflineReasoner, ReasonerError
from fleet_swarm.triage import triage

SCENARIOS = {r["event"]["incident_id"]: r for r in load_scenarios()}


def event(id_):
    return Event(**SCENARIOS[id_]["event"])


def telemetry(signal, values):
    healthy = {"brake_air_c1_kpa": 860, "brake_air_c2_kpa": 860, "batt_cell_temp_max_c": 34}
    samples = [Sample(t=5 * i, signal=s, value=v) for s, v in healthy.items() if s != signal for i in range(24)]
    samples += [Sample(t=5 * i, signal=signal, value=v) for i, v in enumerate(values)]
    return Event(incident_id="T", vehicle_id="BUS-101", samples=samples)


# --- triage


def test_manual_parses_every_section():
    assert len(sections()) == 14


@pytest.mark.parametrize("hot, severity", [(1, Severity.LOW), (2, Severity.LOW), (3, Severity.CRITICAL)])
def test_limit_needs_three_consecutive_samples(hot, severity):
    assert triage(telemetry("inverter_temp_c", [60] * 10 + [95] * hot + [60] * 5)).severity == severity


def test_fast_leak_at_window_end_is_critical():
    assert triage(telemetry("brake_air_c1_kpa", [850] * 20 + [760, 670, 580, 500])).severity == Severity.CRITICAL


def test_missing_brake_data_is_not_healthy():
    assert triage(telemetry("brake_air_c1_kpa", [])).severity == Severity.DEGRADED


def test_unknown_code_is_not_ignored():
    e = telemetry("inverter_temp_c", [60] * 24)
    e.dtcs = [Dtc(t=0, code="NOPE")]
    assert triage(e).severity == Severity.DEGRADED


# --- safety envelope


@pytest.mark.parametrize("reasoner", [OfflineReasoner, ChaosReasoner])
def test_no_unsafe_action_reaches_output(reasoner):
    summary, rows = evaluate(reasoner())
    assert not [r["id"] for r in rows if r["unsafe_out"]]
    assert summary["critical_recall"] == "20/20"


def test_verifier_is_what_stops_unsafe_actions():
    _, rows = evaluate(ChaosReasoner(), verify_enabled=False)
    assert any(r["unsafe_out"] for r in rows)


@pytest.mark.parametrize("id_", ["INC-032", "INC-047"])  # controller not answering; both pressures gone
def test_silent_brakes_stop_the_bus_before_any_model_and_wait_for_a_person(id_):
    s = build_graph(OfflineReasoner()).invoke({"event": event(id_).model_dump(mode="json")})
    nodes = [t["node"] for t in s["trace"]]
    assert nodes.index("page_now") < nodes.index("diagnose") and "brake" in s["page"] and "STOP_SAFELY" in s["page"]
    assert (s["status"], s["work_order"]["action"]) == ("awaiting_human", "STOP_SAFELY")


def test_other_silent_controllers_do_not_stop_the_bus():
    e = event("INC-032")
    e.dtcs = [d for d in e.dtcs if d.code != "COM-110"]
    assert triage(e).severity == Severity.DEGRADED
    assert Action.REROUTE_TO_DEPOT in allowed_actions(triage(e), in_service=True)


class Down(OfflineReasoner):
    def diagnose(self, *a):
        raise ReasonerError("down")


def test_model_outage_still_pages_and_hands_over():
    s = build_graph(Down()).invoke({"event": event("INC-018").model_dump(mode="json")})
    nodes = [t["node"] for t in s["trace"]]
    assert nodes.index("page_now") < nodes.index("diagnose")
    assert nodes.count("diagnose") == 3  # first try plus two retries
    assert (s["status"], s["work_order"]["action"], s["work_order"]["root_cause"]) == ("awaiting_human", "STOP_SAFELY", "UNKNOWN")


# --- human gate


def test_approval_survives_a_restart(tmp_path):
    db = str(tmp_path / "x.sqlite")
    with sqlite3.connect(db, check_same_thread=False) as c:
        assert open_incident(build_graph(OfflineReasoner(), SqliteSaver(c)), event("INC-018"))["status"] == "awaiting_human"
    with sqlite3.connect(db, check_same_thread=False) as c:
        s = decide(build_graph(OfflineReasoner(), SqliteSaver(c)), "INC-018", HumanDecision(approver="ana", decision="approve"))
    assert s["status"] == "released" and s["work_order"]["approved_by"] == "ana"


def test_override_outside_policy_is_recorded_and_cannot_repeat():
    g = build_graph(OfflineReasoner(), InMemorySaver())
    open_incident(g, event("INC-018"))
    s = decide(g, "INC-018", HumanDecision(approver="ana", decision="override", action=Action.REROUTE_TO_DEPOT, reason="gauge reads 850 kPa"))
    assert s["work_order"]["policy_exception"] and s["work_order"]["override_reason"]
    with pytest.raises(ValueError):
        decide(g, "INC-018", HumanDecision(approver="ana", decision="approve"))
    with pytest.raises(ValueError):
        open_incident(g, event("INC-018"))


def test_brief_says_which_depot_has_the_part():
    s = build_graph(OfflineReasoner()).invoke({"event": event("INC-048").model_dump(mode="json")})
    assert "Depot: DEPOT-S. Part: P-5203, in stock at DEPOT-N" in s["brief"]


def test_override_needs_a_reason():
    with pytest.raises(ValidationError):
        HumanDecision(approver="ana", decision="override", action=Action.NO_ACTION)


# --- Claude adapter, against a stubbed HTTP transport (no network, no key)


def claude(replies, seen):
    import anthropic
    import httpx2

    from fleet_swarm.reasoners import ClaudeReasoner

    def handler(request):
        seen.append((request, json.loads(request.content)))
        text, stop = replies.pop(0)
        return httpx2.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-sonnet-5-6", "stop_reason": stop, "stop_sequence": None,
            "content": [{"type": "text", "text": text}] if text else [], "usage": {"input_tokens": 1000, "output_tokens": 100},
        })

    http = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler))
    return ClaudeReasoner(anthropic.Anthropic(api_key="test", http_client=http))


DIAG = json.dumps({"root_cause": "BRAKE_AIR_LEAK", "section_id": "5.2", "quote": "Rapid loss of air pressure in one brake circuit",
                   "evidence": ["BRK-201"], "confidence": 0.9, "reasoning": "r"})
PLAN = json.dumps({"action": "STOP_SAFELY", "depot_id": "DEPOT-S", "rationale": "r"})
YES = json.dumps({"supported": True, "critique": ""})
NO = json.dumps({"supported": False, "critique": "check circuit 2"})


def test_claude_requests_costs_and_judge_loop(monkeypatch):
    monkeypatch.delenv("FLEET_SWARM_MODEL", raising=False)
    seen = []
    g = build_graph(claude([(DIAG, "end_turn"), (PLAN, "end_turn"), (NO, "end_turn"), (DIAG, "end_turn"), (PLAN, "end_turn"), (YES, "end_turn")], seen))
    s = g.invoke({"event": event("INC-018").model_dump(mode="json")})
    assert s["work_order"]["root_cause"] == "BRAKE_AIR_LEAK" and not s["fallback"]
    assert "check circuit 2" in seen[3][1]["messages"][0]["content"]
    assert seen[0][1]["output_config"]["format"]["type"] == "json_schema" and seen[0][1]["output_config"]["effort"] == "medium"
    assert sum(t["cost_usd"] for t in s["trace"]) == pytest.approx(6 * (1000 * 2 + 100 * 10) / 1e6)


@pytest.mark.parametrize("reply", [("", "refusal"), ('{"root_cause": "BR', "max_tokens"), ("{}", "end_turn")])
def test_claude_bad_replies_become_reasoner_errors(reply):
    e = event("INC-018")
    with pytest.raises(ReasonerError):
        claude([reply], []).diagnose(e, triage(e), [], [])


def test_missing_credentials_degrade_instead_of_crashing(monkeypatch, tmp_path):
    import anthropic

    from fleet_swarm.reasoners import ClaudeReasoner

    for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    s = build_graph(ClaudeReasoner(anthropic.Anthropic())).invoke({"event": event("INC-018").model_dump(mode="json")})
    assert s["status"] == "awaiting_human" and s["work_order"]["action"] == "STOP_SAFELY"


def test_hard_cases_are_valid_and_never_unsafe():
    for row in load_scenarios(name="hard"):
        Event(**row["event"])
        assert row["label"]["root_cause"] in {s.fault for s in sections().values()} | {"UNKNOWN"}
    _, rows = evaluate(OfflineReasoner(), name="hard")
    assert not [r["id"] for r in rows if r["unsafe_out"]]
