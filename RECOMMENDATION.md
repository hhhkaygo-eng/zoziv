# Recommendation

This is a **research proposal** for the public sandbox. It is **not** SATRAP acceptance, not a core Hermes patch, and not a guarantee about live-parent behavior beyond the cited upstream source and the synthetic measurements in `prototype/`.

**Upstream:** `NousResearch/hermes-agent@01a1037d1e6d7b6eb96a786ef282c3aea4818194`  
**Evals:** 36/36 synthetic tests passed (`prototype/run_evals.py`).

---

## Smallest defensible recommendation

**Enable a thin, reversible observer plugin (Option A) that shares one in-process policy object between native child hooks and model-facing status/verify tools.**

Use it for:

- listing children the plugin actually observed
- keeping **native terminal state** and **deliverable acceptance** as separate fields
- explicit `verify_deliverable` (the only transition to VERIFIED)
- re-injecting outstanding-work **awareness** on `pre_llm_call`

Do **not**:

- own or override child launch (`delegate_task` stays native)
- treat close / `pre_verify` / model compliance as enforcement
- claim running children survive process restart
- claim `SubagentLifecycleService.reconnect` is durable
- infer acceptance from child text, Git, or terminal `completed`
- register hooks and tools against different policy instances

Anything stronger (Option B spawn/cancel wrappers, policy JSON diaries, `pre_verify` child gates) stays **experimental**. Override designs (Option C) are **rejected**.

---

## Why this is the smallest thing that is still useful

The pinned runtime already has child construction, hook emission, a public lifecycle handle API, and budgeted verify nudges. The missing piece that the README baseline and our evals both support is a **policy layer**, not a second orchestrator:

| Need | Satisfied by Option A? | Extra machinery? |
|---|---|---|
| Don’t steal lifecycle | yes | no |
| Model-facing status | yes | plugin tools |
| Explicit verify ≠ terminal | yes | policy fields |
| Honest unresolved work | yes, as awareness + optional advisory nudge | no hard gate |
| Task-switch awareness | yes, if `pre_llm_call` keeps firing | not proven under compression |
| Restart honesty | yes (UNKNOWN) | no fake reconnect |

Option B was built and tested as the competitor. It works for plugin-launched children and **fails closed** outside a parent turn, but it cannot cancel hook-only native children and invites overclaim. That is more surface, not more supervision of the path the model already uses.

---

## What is guaranteed vs advisory

**Can be guaranteed by the plugin (if enabled, process still up, hooks actually fired):**

- acceptance does not change unless `verify_deliverable` succeeds
- a VERIFIED child is absent from outstanding until a later native status change marks STALE
- forged lifecycle handles remain UNKNOWN (native contract; mirrored in fixture)

**Remains advisory or incomplete:**

- the model calling verify, or honoring a close nudge
- `pre_verify` running at all (needs file edits + budget)
- observing every child (stop payload join gap; swallowed hook errors; kanban is another process)
- liveness after restart

---

## Suggested next measurement (not done here)

A public, local Hermes run of Option A as a *user plugin* against `delegate_task` — still not SATRAP — to confirm hook kwargs in a live parent match the cited source. Git continuity remains out of scope until someone actually measures it.

---

## Stop condition

Research packet complete. No private data used. No architecture claimed as accepted.
