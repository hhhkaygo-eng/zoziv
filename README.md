# SATRAP supervision research sandbox

This public repository is a Grok 4.6 research environment. It is deliberately separated from private SATRAP/Workbench source.

## Goal

Design the strongest practical supervision architecture that can be built from verified native Hermes primitives without silently turning advisory behavior into hard guarantees or duplicating child lifecycle authority.

## Public-safe evidence baseline

Treat these as provided experimental facts, not as universal truths:

- upstream runtime studied: `NousResearch/hermes-agent@01a1037d1e6d7b6eb96a786ef282c3aea4818194`;
- normal plugin registration exposes native hooks and model-facing tools;
- in one real-parent experiment, hooks and tools shared the same in-process policy instance;
- explicit deliverable verification changed policy state from pending to verified and removed the child from outstanding work;
- terminal child state was kept separate from deliverable acceptance;
- one genuine unrelated task-switch case retained child awareness;
- current measured close behavior is advisory and budget-bounded, not universal hard enforcement;
- Git continuity was not cleanly measured in the correction run.

No private repository source is required to work on this sandbox.

## Rules

- Do not seek or infer private SATRAP/Workbench/Beyond/ZENITH code.
- Do not use secrets, credentials, production endpoints, or private prompts.
- Do not claim access to private evidence.
- Use public upstream Hermes source plus synthetic fixtures/prototypes.
- Every strong claim must be tied to reproducible evidence in this repo.
- Prefer reversible, thin integrations over core forks or duplicate lifecycle authorities.
- Treat your output as research/proposal, not accepted SATRAP architecture.

## Packet (this checkout)

| Path | Role |
|---|---|
| `RECOMMENDATION.md` | Smallest defensible recommendation |
| `research/UPSTREAM_SURFACE_MAP.md` | Pinned Hermes plugin/hook/child map |
| `research/FAILURE_AND_THREAT_MODEL.md` | Failure catalog + guarantee vs advisory |
| `research/ARCHITECTURE_OPTIONS.md` | A/B/C/D comparison |
| `research/EVALUATION_PLAN.md` | What was tested and what was not |
| `research/RESULTS.md` | Measurements and negative results |
| `research/ADOPTION_MATRIX.md` | ADOPT / guardrails / experimental / REJECT |
| `research/REPRODUCIBILITY.md` | How to re-run |
| `prototype/` | Executable Option A/B fixtures + evals |

```bash
PYTHONPATH=. python3 prototype/run_evals.py
```

Read `MISSION.md` for the original charge. This tree is research output, not an accepted architecture.
