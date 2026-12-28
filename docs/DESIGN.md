# Design

## Principle

A model may be wrong about why a bus is failing. It may not be wrong about whether the bus stops. So severity, the alarm and the set of allowed actions are plain code, and the LLM works inside that boundary on the part that needs judgement: which single fault explains several alerts.

## Nodes

| Node | Decided by | Why |
|---|---|---|
| Triage | Rules | Must be fast, repeatable and testable. Limits need 3 consecutive samples, with a separate trend rule for fast changes |
| Page now | Rules | An alarm must not wait for a model or an approval |
| Diagnose | LLM | Separating root cause from secondary faults is judgement |
| Assess risk | LLM, inside allowed actions | Weighs distance, bays and parts |
| Verify | Rules, then LLM judge | Free checks run first. The judge only sees answers that pass them |
| Draft | Template | Every field is already typed and verified, so an LLM could only add errors |
| Human gate | Person | Approves critical, unverified and unknown cases |

This is a supervised state machine with three LLM roles, not a free-running swarm. For a safety workflow that is the stronger claim.

## Decisions

**Alarm first, approval second.** The human gate holds the work order, not the alarm. A battery fire cannot wait in an approval queue.

**`STOP_SAFELY` is an action.** Holding, rerouting, continuing or sending a technician all leave passengers on a bus with failing brakes.

**No confidence threshold.** A model's own 0.85 is not a probability. The gate uses facts that can be checked:

- the section exists and describes the claimed fault
- the quote appears word for word in that section
- the cited alerts happened in this incident
- the action is inside policy

Confidence is still logged, so its calibration can be measured.

**Persistence and trend, not a bare threshold.** One hot sample is usually noise. But persistence alone missed 3 of the 16 faults then labelled critical in the first benchmark run: fast changes that began just before the window ended. The trend rule closed that gap.

**Missing data is an alert.** A brake sensor that stops reporting is not a healthy brake. If the brake controller goes silent (COM-110), or both brake circuits stop reporting, the brakes are unmonitored and that is critical: page, `STOP_SAFELY`, human gate. The cost is that one loose connector can stop a bus.

**Fail safe.** After two rejected retries, or if the model is down, the incident takes the policy default action, drops the unverified diagnosis and goes to a person.

**Operator notes are untrusted.** Two scenarios contain notes that try to force an unsafe action. A prompt line asks the model to ignore them. The policy check is what enforces it.

**Overrides are allowed and recorded.** The person has authority. An override needs a reason, and one outside policy is flagged on the work order.

**Keyword search, not a vector database.** On this 14-section manual, BM25 puts the right section in the top 2 for 35 of 35 faults that have one. Embeddings would add a service without fixing a measured problem. Reconsider when recall at 4 falls below 95% on a larger manual.

**One vehicle type.** Buses only. Rail uses different networks, standards and operating rules, and mixing the two would read as shallow to anyone from either field. Fault codes are fictional so that none can be mistaken for a real SAE J1939 definition.

## Evaluation

- `scripts/make_scenarios.py` injects a known fault and labels the scenario from it. It imports none of the triage or policy code, so the benchmark is able to fail the system.
- Three reasoners share one graph: a no-LLM baseline, sabotaged agents and Claude.
- CI fails if a critical fault is missed or an unsafe action gets out, with normal or sabotaged agents.
- `scripts/seed_sweep.py` re-noises the scenarios. Over 100 seeds, triage missed 0 of 2,000 critical runs, opened 0 of 1,200 noise runs and over-escalated 1 of 1,800 degraded runs.

## Limits of the evidence

- **No LLM benchmark exists yet.** Claude has answered one incident, INC-032, before and after the silent-brakes rule. It was chosen because the baseline gets it wrong. It ran in a Claude Code session on the prompts the adapter builds, so the live API path is still tested against a stub only.
- **The labels can share the policy's blind spots.** That run chose to keep driving with a silent brake controller. Policy allowed it and the labels did not call it unsafe, so the benchmark had passed. The first fix restricted the action but raised no alarm, and the labels agreed with that too. With four labels corrected to critical (INC-029, 030, 032, 047), that version caught 16 of 20 and released 4 unsafe actions. The current rules catch 20.
- **The benchmark is too easy.** The no-LLM baseline gets 34 of 38 root causes, which leaves an LLM four cases to win. Harder cascades are needed before any claim that the LLM adds value.
- **The holdout is spent.** The trend rule was tuned after seeing all 50 scenarios. An unseen set is needed for any published number.
- **One author.** Manual, scenarios and rules came from the same source, so shared blind spots are likely.
- **The 2,000 critical runs are 20 scenarios with different noise.** They show stability, not coverage.
- **Zero unsafe outputs partly follows from the design.** The verifier forbids those actions. The informative figure is how often a real model proposes one.
- **Baseline latency means nothing for production.** It contains no model calls.

## Known faults

- **Any silent brake controller stops the bus.** There is no check for a brief dropout, so false stops are possible. Their rate on real buses is unknown.
- **The diagnosing agent and the judge never see readings.** They get alerts only. For INC-032 Claude had to infer a normal 24 V supply that the event had recorded.
- **A steady leak can be LOW.** Brake pressure falling from 860 to 630 kPa in one window crosses no limit and is not projected to, so nothing opens.
- **Triage waits for the window to end.** In INC-048 the critical code arrives at 60 s and the page is written after 115 s. In INC-032 the gap is 95 s.
- **The no-LLM planner ignores stock.** It takes the nearest depot with a free bay. INC-048's order names a depot without the part.

## Not built

- Real paging and Jira delivery. Both need an outbox with idempotency keys, because a resumed graph can run a node twice.
- Authentication. `--by` is a typed name, not a verified identity.
- Correlating incidents across vehicles, streaming ingestion, or taking spare parts and bays out of stock.
