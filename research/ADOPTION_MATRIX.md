# Adoption matrix

Decisions are **PROPOSAL** for this public sandbox. They are **not** SATRAP acceptance.

Scale (mission): `ADOPT` · `ADOPT_WITH_GUARDRAILS` · `KEEP_EXPERIMENTAL` · `REJECT`.

Guardrail language is mandatory wherever a primitive is advisory.

---

## Native Hermes primitives (use, don’t wrap-as-core)

| Primitive | Decision | Why |
|---|---|---|
| Plugin `register(ctx)` + `plugin.yaml` | **ADOPT** | Supported extension path (SOURCE FACT). Reversible. |
| `register_hook` / `invoke_hook` isolation | **ADOPT** | Process singleton bus; callback isolation. |
| `subagent_start` / `subagent_stop` as *observations* | **ADOPT_WITH_GUARDRAILS** | Required for awareness; join gap (no `child_subagent_id` on stop) means completeness is not guaranteed. |
| `pre_llm_call` context injection for outstanding work | **ADOPT_WITH_GUARDRAILS** | Best awareness rail that is not a stop-gate. Ephemeral; not persisted; compression untested. Never call it enforcement. |
| `pre_verify` as unresolved-child close gate | **KEEP_EXPERIMENTAL** | SOURCE FACT: only fires on file edits; budget `max_verify_nudges`. Incomplete close. Useful extra nudge, not a gate. |
| `pre_tool_call` block of `delegate_task` / close tools | **KEEP_EXPERIMENTAL** | Hard for one tool, not for the turn. Easy to abuse into a covert lock. |
| `pre_tool_call` block of unrelated tools to force verify | **REJECT** | Turns advisory supervision into hard lock; breaks unrelated parent work (F7/F8). |
| `SubagentLifecycleService` for *plugin-initiated* children | **ADOPT_WITH_GUARDRAILS** | Public, handle-based, no live agent. Requires active parent; no restart reconnect; do not use as the only spawn path for the model. |
| `SubagentLifecycleService.reconnect` as durability | **REJECT** | Specified unavailable after restart (SOURCE FACT). |
| Persisting HMAC secrets to fake reconnect | **REJECT** | Lies about the native contract. |
| Overriding `delegate_task` | **REJECT** | Duplicate lifecycle authority; `allow_tool_override`; upgrade-fragile; C diverged (MEASUREMENT). |
| Importing private `delegate_tool` helpers / mutating `_active_children` | **REJECT** | Explicitly out of the public contract (SOURCE FACT). |
| Async-delegation SQLite as acceptance ledger | **REJECT** | Different asset (completion delivery). No acceptance state. |
| Kanban hooks as a substitute parent-child ledger | **KEEP_EXPERIMENTAL** | Different process; useful observer, not the in-process policy. |
| verify-on-stop / coding evidence nudge | **ADOPT** *for code edits only* | Do not reuse as child-deliverable acceptance. |
| Git-based continuity of children | **REJECT** *(claim)* | PROVIDED EXPERIMENT: not cleanly measured. No eval invented. |

---

## Proposed plugin primitives (Option A / B)

| Primitive | Decision | Why |
|---|---|---|
| Single in-process `Policy` singleton shared by hooks and tools | **ADOPT** | PROVIDED EXPERIMENT + MEASUREMENT; split-brain fails. |
| Distinct `native_status` vs `acceptance` | **ADOPT** | PROVIDED EXPERIMENT + MEASUREMENT. |
| `verify_deliverable` tool (explicit, predicate in parent) | **ADOPT_WITH_GUARDRAILS** | Only acceptance path. Predicate must stay narrow; stale-on-later-stop required. |
| `list_supervised_children` / `child_status` / `outstanding_work` | **ADOPT** | Model-facing status. Tools must read the same singleton. |
| `model_claim_done` as acceptance | **REJECT** | Overclaim surface; recorded only. |
| Infer VERIFIED from child summary text | **REJECT** | F12 MEASUREMENT. |
| Option A thin observer plugin | **ADOPT_WITH_GUARDRAILS** | Smallest design that survives evals. Guardrails: honesty about join gap, close, restart. |
| Option B spawn/cancel wrappers | **KEEP_EXPERIMENTAL** | Honest extra surface; does not cover native `delegate_task` children; easy to overclaim. |
| Option C override supervisor | **REJECT** | Duplicate authority. |
| Policy JSON snapshot | **KEEP_EXPERIMENTAL** | Allowed as an acceptance diary if reload marks running rows UNKNOWN. Not a child runtime. |
| Labeling any of the above “enforcement” or “SATRAP accepted” | **REJECT** | Mission hard boundary + evals. |

---

## Guardrail checklist (if Option A is enabled)

1. One `Policy` object per process, created in `register()` and/or `get_shared_policy()`.
2. Do not launch or cancel children from the plugin unless a later, separate experiment opts into Option B.
3. Never set VERIFIED except in `verify_deliverable`.
4. `pre_verify` messages must include that they are advisory and must not claim to fire when `_edited` is empty.
5. After restart, running → UNKNOWN; never LIVE.
6. Unjoinable stops → `lost-*`, never silent drop, never fake join.
7. Disable plugin ⇒ zero native behavior change.
