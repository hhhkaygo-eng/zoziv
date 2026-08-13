# Grok 4.6 autonomous research mission

## Objective

Using only this public sandbox plus public upstream sources, perform a deep design study of agent-child supervision for a Hermes-like runtime. The target is not a universal theory; it is a practical, auditable architecture that preserves native lifecycle authority while adding model-facing status, explicit deliverable verification, honest unresolved-work handling, and robust awareness across long task switches.

## Workstreams

1. Inspect the pinned public Hermes source and map the relevant plugin/tool/hook lifecycle precisely.
2. Build a threat/failure model: lost children, terminal≠accepted confusion, stale verification, instance divergence, duplicate registries, tool/hook split-brain, advisory-loop exhaustion, context loss, process restart, concurrent children, malformed artifacts, malicious/incorrect child output, model overclaiming, and observability failures.
3. Generate at least three architecture options, including a minimal thin-plugin option. Compare lifecycle ownership, state model, persistence needs, concurrency, failure behavior, operational cost, reversibility, and upgrade sensitivity.
4. Build synthetic executable prototypes or simulations for the strongest two options. Do not fork upstream Hermes core unless only as a clearly separated comparison branch/patch; prefer plugin-normal paths.
5. Create adversarial and long-horizon evaluations, including multiple concurrent children, unrelated parent work, failed/unsatisfied deliverables, verified children disappearing from outstanding state, runtime restarts, and close attempts with unresolved work.
6. Determine exactly what can be guaranteed and what remains advisory. Never label model compliance as enforcement.
7. Produce an adoption decision matrix: `ADOPT`, `ADOPT_WITH_GUARDRAILS`, `KEEP_EXPERIMENTAL`, or `REJECT` for each primitive.

## Required deliverables

- `research/UPSTREAM_SURFACE_MAP.md`
- `research/FAILURE_AND_THREAT_MODEL.md`
- `research/ARCHITECTURE_OPTIONS.md`
- `research/EVALUATION_PLAN.md`
- `research/RESULTS.md`
- `research/ADOPTION_MATRIX.md`
- synthetic prototype/tests under `prototype/`
- reproducibility instructions
- final `RECOMMENDATION.md`

## Quality bar

Be aggressive in falsification. Search for counterexamples to your preferred design. Distinguish source fact, experiment result, inference, and proposal. Record exact upstream refs. Do not hide negative results. If a claim cannot be demonstrated, downgrade it.

## Hard boundaries

Public data only. No private repo access, no production mutations, no credentials, no Beyond, no ZENITH, no owner impersonation, no claim of SATRAP acceptance. Work only in this sandbox/fork/branch and stop after the research packet is complete.
