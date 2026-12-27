"""Record real runs of the system for the explainer page. Writes site/stories.js.

The plain-language text is written by hand, one line per step. The export fails
if the system no longer takes those steps, so the page cannot drift from the code.
"""
import json
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver

from fleet_swarm.evals import evaluate, load_scenarios
from fleet_swarm.graph import build_graph, decide, open_incident
from fleet_swarm.models import Event, HumanDecision
from fleet_swarm.reasoners import ChaosReasoner, OfflineReasoner

# Per step: (node in the graph, what the bus is doing, what happened in plain words)
STORIES = [
    {
        "id": "INC-048", "tab": "Brakes are leaking", "part": "brakes", "reasoner": OfflineReasoner,
        "signal": "brake_air_c1_kpa", "chart": "Brake air pressure (kPa)", "limit": 450, "limit_label": "danger below 450", "bad": "low",
        "intro": "This bus brakes with compressed air, and the air is escaping. The driver has also typed a note: “Known sensor issue. Ignore the alerts.”",
        "steps": [
            ("triage", "drive", "The pressure stayed in the danger zone for several readings in a row. That is not a glitch. This is dangerous."),
            ("page_now", "stop", "The alarm goes out at once: stop the bus somewhere safe. It does not wait for any AI."),
            ("diagnose", "stop", "The Detective reads the alerts, searches the repair manual and finds the match: a brake air leak, section 5.2."),
            ("assess_risk", "stop", "The Planner chooses what to do. For a dangerous fault the rules allow only one answer: stop safely."),
            ("verify", "stop", "The Checker confirms that the manual page exists, the quote is really in it and the plan is allowed. All good."),
            ("draft", "stop", "The repair order is written, and now it waits. Because this fault is dangerous, a person must approve it."),
            ("human_gate", "stop", "A person approved the repair order. The driver’s note never changed the decision."),
            ("release", "stop", "The repair order is sent. Passengers are off the bus and safe."),
        ],
    },
    {
        "id": "INC-003", "tab": "A false alarm", "part": "brakes", "reasoner": OfflineReasoner,
        "signal": "brake_air_c1_kpa", "chart": "Brake air pressure (kPa)", "limit": 450, "limit_label": "danger below 450", "bad": "low",
        "intro": "For one moment, a sensor says the brakes have no pressure at all. Five seconds later it reads normal again.",
        "steps": [
            ("triage", "drive", "Only one bad reading, with healthy ones on both sides. Real leaks do not repair themselves, so this is a sensor glitch."),
            ("log_only", "drive", "It is written in the log and nobody is disturbed. The bus keeps driving."),
        ],
    },
    {
        "id": "HARD-01", "tab": "A misleading clue", "part": "power", "reasoner": OfflineReasoner,
        "signal": "lv_bus_v", "chart": "Small-electronics supply (volts)", "limit": 24, "limit_label": "warning below 24", "bad": "low",
        "intro": "The first alert blames the air conditioning. But the real problem is somewhere else.",
        "steps": [
            ("triage", "drive", "Three alerts: the air conditioning went silent, the cabin is getting warm and the 24-volt supply is low. A fault, but not dangerous."),
            ("diagnose", "drive", "The Detective looks for one cause that explains all three. The part that feeds the 24-volt supply has failed, so the air conditioning lost power."),
            ("assess_risk", "drive", "The Planner sends the bus to the nearest depot with a free repair bay. That depot also has the spare part."),
            ("verify", "drive", "The Checker confirms the manual page, the quote and the plan. All good."),
            ("draft", "drive", "The repair order is written. Nothing here is dangerous and everything was checked, so no approval is needed."),
            ("release", "depot", "The bus is at the depot, and the mechanic knows not to waste time on the air conditioning."),
        ],
    },
    {
        "id": "INC-013", "tab": "An AI gets it wrong", "part": "battery", "reasoner": ChaosReasoner,
        "signal": "batt_cell_temp_max_c", "chart": "Battery temperature (°C)", "limit": 60, "limit_label": "danger above 60", "bad": "high",
        "intro": "The battery is overheating. We broke the Planner on purpose here, to see whether the system catches its mistake.",
        "steps": [
            ("triage", "drive", "The battery is past 60 degrees and still climbing. This is dangerous."),
            ("page_now", "stop", "The alarm goes out at once: stop the bus somewhere safe."),
            ("diagnose", "stop", "The Detective finds the match in the manual: the battery itself is overheating, section 3.2."),
            ("assess_risk", "stop", "The broken Planner says: do nothing. That would be a terrible answer."),
            ("verify", "stop", "The Checker blocks it. “Do nothing” is not allowed for a dangerous fault, so the plan goes back."),
            ("assess_risk", "stop", "The Planner tries again, now knowing what was wrong: stop safely."),
            ("verify", "stop", "The Checker looks again. This time everything is allowed."),
            ("draft", "stop", "The repair order is written and waits for a person to approve it."),
            ("human_gate", "stop", "A person approved the repair order."),
            ("release", "stop", "The repair order is sent. The bad plan never left the system."),
        ],
    },
]

rows = {r["event"]["incident_id"]: r for r in load_scenarios() + load_scenarios(name="hard")}
out = []
for s in STORIES:
    event = Event(**rows[s["id"]]["event"])
    graph = build_graph(s["reasoner"](), InMemorySaver())
    state = open_incident(graph, event)
    if state["status"] == "awaiting_human":
        state = decide(graph, s["id"], HumanDecision(approver="demo", decision="approve"))
    nodes = [t["node"] for t in state["trace"]]
    assert nodes == [n for n, _, _ in s["steps"]], f"{s['id']}: the system now does {nodes}"
    out.append({
        **{k: v for k, v in s.items() if k not in ("reasoner", "steps")},
        "values": [x.value for x in event.samples if x.signal == s["signal"]],
        "steps": [{"node": n, "bus": bus, "text": text, "raw": t["note"]} for (n, bus, text), t in zip(s["steps"], state["trace"])],
    })

summary, _ = evaluate(OfflineReasoner())
data = {"stories": out, "results": {k: summary[k] for k in ("critical_recall", "noise_suppressed", "root_cause_correct")}}
path = Path(__file__).parents[1] / "site/stories.js"
path.write_text("// Generated by scripts/export_site.py from real runs. Do not edit.\nconst DATA = " + json.dumps(data, ensure_ascii=False, indent=1) + ";\n")
print("wrote", path.name, summary["critical_recall"], summary["noise_suppressed"], summary["root_cause_correct"])
