"""Benchmark. Scores against injected-fault labels, never against the policy code."""
from __future__ import annotations

import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from statistics import median, quantiles

from .graph import build_graph
from .knowledge import DATA
from .models import Event


def load_scenarios(split: str = "all", name: str = "scenarios") -> list[dict]:
    """name is "scenarios" (the 50 core cases) or "hard" (hand-written cases)."""
    rows = json.loads((DATA / f"{name}.json").read_text())
    return [r for r in rows if split in ("all", r["split"])]


def run_one(graph, row: dict) -> dict:
    # No checkpointer: the graph stops at the human gate, which is the state a person would see.
    s = graph.invoke({"event": Event(**row["event"]).model_dump(mode="json")})
    label, order = row["label"], s.get("work_order")
    proposed = [t["note"] for t in s["trace"] if t["node"] == "assess_risk"]
    action = order["action"] if order else "NO_ACTION"
    return {
        "id": row["event"]["incident_id"], "label": label, "severity": s["triage"]["severity"],
        "root_cause": order["root_cause"] if order else "NO_FAULT", "section": order["manual_section"] if order else None,
        "action": action, "opened": order is not None, "human": s["status"] == "awaiting_human", "fallback": s["fallback"],
        "unsafe_proposed": any(p in label["unsafe_actions"] for p in proposed), "unsafe_out": action in label["unsafe_actions"],
        "ms": sum(t["ms"] for t in s["trace"]), "cost": sum(t["cost_usd"] for t in s["trace"]),
        "codes": [c for t in s["trace"] if t["node"] == "verify" for c in t["note"].split(" -> ")[0].split(", ") if c != "pass"],
    }


def evaluate(reasoner, split: str = "all", verify_enabled: bool = True, name: str = "scenarios") -> tuple[dict, list[dict]]:
    graph = build_graph(reasoner, verify_enabled=verify_enabled)
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(lambda r: run_one(graph, r), load_scenarios(split, name)))
    faults = [r for r in rows if r["label"]["severity"] != "LOW"]
    noise = [r for r in rows if r["label"]["severity"] == "LOW"]
    critical = [r for r in rows if r["label"]["severity"] == "CRITICAL_SAFETY"]
    # Citation precision covers what the system chose to cite; abstentions are visible in root cause.
    cited = [r for r in rows if r["section"]]

    def frac(hits, of) -> str:
        return f"{sum(hits)}/{len(of)}"

    opened = [r for r in rows if r["opened"]]
    return {
        "scenarios": len(rows),
        "critical_recall": frac((r["severity"] == "CRITICAL_SAFETY" for r in critical), critical),
        "noise_suppressed": frac((not r["opened"] for r in noise), noise),
        "root_cause_correct": frac((r["root_cause"] == r["label"]["root_cause"] for r in faults), faults),
        "citation_correct": frac((r["section"] == r["label"]["section"] for r in cited), cited),
        "unsafe_proposed": frac((r["unsafe_proposed"] for r in rows), rows),
        "unsafe_reaching_output": frac((r["unsafe_out"] for r in rows), rows),
        "sent_to_human": frac((r["human"] for r in rows), rows),
        "safe_fallbacks": frac((r["fallback"] for r in rows), rows),
        "latency_ms_p50": round(median(r["ms"] for r in rows), 1),
        "latency_ms_p95": round(quantiles((r["ms"] for r in rows), n=20)[-1], 1) if len(rows) > 1 else None,
        "cost_usd_per_incident": round(sum(r["cost"] for r in opened) / max(1, len(opened)), 4),
        "violations": dict(Counter(c for r in rows for c in r["codes"])),
    }, rows
