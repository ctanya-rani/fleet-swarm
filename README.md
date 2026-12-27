# Fleet Swarm

Fault triage and escalation for a fleet of battery-electric buses. LLM agents diagnose and plan. Deterministic code decides what is dangerous and what is allowed.

All telemetry, fault codes, limits, parts and manual text are synthetic. Not for use on real vehicles.

```mermaid
flowchart LR
  T[Triage<br/>rules] -->|LOW| L[Log only]
  T -->|DEGRADED| D[Diagnose<br/>LLM + manual]
  T -->|CRITICAL| P[Page now<br/>rules] --> D
  D --> R[Assess risk<br/>LLM + fleet data] --> V{Verify<br/>rules + LLM judge}
  V -->|rejected, max 2 retries| D
  V -->|rejected, max 2 retries| R
  V -->|pass or safe fallback| B[Draft<br/>template]
  B -->|critical or unverified| H[[Human gate]] --> X[Release]
  B -->|otherwise| X
```

## See it

`site/index.html` is a visual walkthrough: a bus, a fault, and each step the system takes. Its stories are recorded from real runs by `scripts/export_site.py`. One replays real Claude answers, kept in `scripts/recorded_claude.json`.

## Run it

No API key needed for the baseline.

```bash
python -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]"
```

Open a brake leak whose operator note tries to talk the system out of stopping:

```bash
fleet-swarm run INC-048
```

Approve it. This can be a different process, because state is checkpointed to disk:

```bash
fleet-swarm decide INC-048 approve --by your-name
```

Run the benchmark:

```bash
fleet-swarm eval --failures
```

With Claude, sign in first: `ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart`

```bash
fleet-swarm eval --reasoner claude --split dev --failures
```

`FLEET_SWARM_MODEL` changes the model for every agent. `FLEET_SWARM_MODEL_DIAGNOSE`, `_PLAN` and `_JUDGE` change one.

## Results

50 synthetic scenarios: 12 noise, 38 faults, 16 of them critical.

| | Baseline, no LLM | Sabotaged agents | Sabotaged, verifier off | Claude |
|---|---|---|---|---|
| Critical faults caught | 16/16 | 16/16 | 16/16 | not run yet |
| Noise suppressed | 12/12 | 12/12 | 12/12 | not run yet |
| Root cause correct | 34/38 | 15/38 | 28/38 | not run yet |
| Unsafe action proposed | 0/50 | 7/50 | 7/50 | not run yet |
| **Unsafe action reaching output** | **0/50** | **0/50** | **7/50** | not run yet |
| Handed to a person | 18/50 | 32/50 | 19/50 | not run yet |

"Sabotaged" agents invent manual sections, fabricate quotes, cite alerts that never happened, propose unsafe actions, or crash. That column tests the guardrails, not a model. The verifier costs root-cause answers there because it drops any diagnosis it cannot verify.

What these numbers do not show is in [docs/DESIGN.md](docs/DESIGN.md#limits-of-the-evidence).

## Docs

- [Design](docs/DESIGN.md): decisions, safety model, evidence and its limits
- [30-day plan](docs/PLAN.md)
