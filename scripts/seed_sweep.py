"""Re-run triage on re-noised copies of the scenarios. Usage: seed_sweep.py [seeds]"""
import json
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from fleet_swarm.models import Event
from fleet_swarm.triage import triage

seeds = int(sys.argv[1]) if len(sys.argv) > 1 else 100
make = Path(__file__).with_name("make_scenarios.py")
wrong, total = Counter(), Counter()
with tempfile.TemporaryDirectory() as tmp:
    for seed in range(1, seeds + 1):
        out = Path(tmp) / "s.json"
        subprocess.run([sys.executable, make, str(seed), out], check=True, stdout=subprocess.DEVNULL)
        for row in json.loads(out.read_text()):
            want, got = row["label"]["severity"], triage(Event(**row["event"])).severity
            total[want] += 1
            if got != want:
                wrong[f"{row['event']['incident_id']} want {want} got {got}"] += 1
print("runs per severity:", dict(total))
for k, n in wrong.most_common():
    print(f"{n:4}/{seeds}  {k}")
