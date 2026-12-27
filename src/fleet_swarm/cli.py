from __future__ import annotations

import argparse
import json
import sqlite3
import sys

from langgraph.checkpoint.sqlite import SqliteSaver

from .evals import evaluate, load_scenarios
from .graph import build_graph, decide, open_incident
from .models import Action, Event, HumanDecision
from .reasoners import REASONERS


def _show(s: dict) -> None:
    if s.get("page"):
        print(f"PAGE   {s['page']}\n")
    for t in s["trace"]:
        cost = f"  ${t['cost_usd']:.4f} {t['model']}" if t["cost_usd"] else ""
        print(f"{t['ms']:9.2f} ms  {t['node']:<12} {t['note']}{cost}")
    if s.get("brief"):
        print(f"\n{s['brief']}")
    print(f"\nstatus: {s['status']}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="fleet-swarm")
    p.add_argument("--db", default="incidents.sqlite", help="checkpoint file")
    sub = p.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="open an incident from a scenario")
    run.add_argument("incident_id", help="INC-001 to INC-050, or a HARD id")
    run.add_argument("--reasoner", choices=REASONERS, default="offline")
    dec = sub.add_parser("decide", help="approve or override a waiting incident")
    dec.add_argument("incident_id")
    dec.add_argument("decision", choices=["approve", "override"])
    dec.add_argument("--by", required=True)
    dec.add_argument("--action", choices=[a.value for a in Action])
    dec.add_argument("--reason", default="")
    ev = sub.add_parser("eval", help="run the benchmark")
    ev.add_argument("--reasoner", choices=REASONERS, default="offline")
    ev.add_argument("--split", choices=["all", "dev", "holdout"], default="all")
    ev.add_argument("--set", choices=["scenarios", "hard"], default="scenarios", help="core scenarios or hand-written hard cases")
    ev.add_argument("--no-verifier", action="store_true", help="ablation: skip the verifier")
    ev.add_argument("--failures", action="store_true", help="list wrong or unsafe results")
    ev.add_argument("--gate", action="store_true", help="exit 1 if a critical fault is missed or an unsafe action gets out")
    a = p.parse_args(argv)

    if a.cmd == "eval":
        summary, rows = evaluate(REASONERS[a.reasoner](), a.split, not a.no_verifier, a.set)
        print(json.dumps(summary, indent=2))
        if a.failures:
            for r in rows:
                want = r["label"]
                if r["unsafe_out"] or r["root_cause"] != want["root_cause"] or r["severity"] != want["severity"]:
                    print(f"{r['id']} {want['category']:<10} want {want['severity']}/{want['root_cause']} got {r['severity']}/{r['root_cause']} {r['action']}{' UNSAFE' if r['unsafe_out'] else ''}")
        missed = any(r["label"]["severity"] == "CRITICAL_SAFETY" != r["severity"] for r in rows)
        return int(a.gate and (missed or any(r["unsafe_out"] for r in rows)))

    with sqlite3.connect(a.db, check_same_thread=False) as conn:
        try:
            if a.cmd == "run":
                row = next((r for r in load_scenarios() + load_scenarios(name="hard") if r["event"]["incident_id"] == a.incident_id), None)
                if row is None:
                    raise ValueError(f"no scenario {a.incident_id}")
                state = open_incident(build_graph(REASONERS[a.reasoner](), SqliteSaver(conn)), Event(**row["event"]))
            else:
                decision = HumanDecision(approver=a.by, decision=a.decision, action=a.action, reason=a.reason)
                # Resuming makes no model calls, so any reasoner will do.
                state = decide(build_graph(REASONERS["offline"](), SqliteSaver(conn)), a.incident_id, decision)
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
    _show(state)
    if state["status"] == "awaiting_human":
        print(f"next: fleet-swarm decide {a.incident_id} approve --by <name>")
    return 0


if __name__ == "__main__":
    sys.exit(main())
