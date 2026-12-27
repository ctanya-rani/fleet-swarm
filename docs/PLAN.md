# 30-day plan

Order of work: evidence, then the dashboard, then polish. The repo is publishable from day 14; everything later is upside.

**Already done:** typed graph, triage, policy, verifier, human gate, baseline and sabotage benchmarks, CI.

## Week 1: make the evidence real (days 1-7)

- [ ] Read every file in `src/` and be able to explain each decision in `DESIGN.md` without notes
- [ ] Review all limits, codes and manual sections against engineering judgement, and correct what is unrealistic
- [ ] Write 30 harder scenarios in `scripts/hard_cases.json` (1 drafted): two faults at once, misleading first alert, drifting sensor, conflicting sensors, normal maintenance state
- [ ] Label them by hand before running anything. Keep 15 unseen as the new holdout
- [ ] Run Claude on the dev split and read every failure

**Exit test:** baseline root-cause accuracy on the harder set is below 70%. If not, the set is still too easy.

## Week 2: improve and publish v1 (days 8-14)

- [ ] Fix failures one change at a time, keeping a log of what changed and what moved
- [ ] Compare models per role on accuracy, cost and latency. Route to a cheaper one only where the numbers hold
- [ ] Try letting Diagnose search the manual itself. Keep it only if it beats fixed retrieval
- [ ] Compare against one single prompt that does everything. If it wins, say so
- [ ] Check whether logged confidence predicts correctness
- [ ] Run the holdout once and fill in the README table
- [ ] Add a license, make the repo public, publish v1

**Exit test:** the Claude column is complete and includes failures.

## Week 3: dashboard (days 15-21)

- [ ] FastAPI: open incident, read incident, decide
- [ ] Postgres checkpointer on Supabase, replacing SQLite for the hosted version
- [ ] Next.js on Vercel: incident list, step-by-step trace with citations and cost, approve or override dialog
- [ ] Public visitors replay recorded runs. Live runs need a login and a daily spend cap, or strangers spend the API budget
- [ ] Sign-in for approvers, so approvals carry a real identity

**Exit test:** a stranger can follow one incident from fault to approval in 90 seconds.

## Week 4: harden and tell the story (days 22-30)

- [ ] J1939 DM1 decoder: raw CAN frame to SPN, FMI and occurrence count, with tests
- [ ] Outbox for pages and tickets, with idempotency keys
- [ ] 90-second video: brake leak, hostile note, rejected proposal, human approval
- [ ] Write-up: the 3 critical faults the first version missed, how the benchmark caught them, what the LLM did and did not add, cost per incident

## Cut in this order if time runs short

1. Supabase and live runs (keep recorded replays)
2. Outbox
3. DM1 decoder

Never cut the harder scenarios or the holdout. Without them the project is a demo.

## Before going public

- [ ] No data, codes, documents or names from any employer
- [ ] If the write-up mentions a patent, check who it is assigned to and describe only what is published
