# Architecture options

All options assume the pinned Hermes public surface
(`NousResearch/hermes-agent@01a1037d1e6d7b6eb96a786ef282c3aea4818194`)
and the constraints in `UPSTREAM_SURFACE_MAP.md`.

This document is **PROPOSAL** except where it restates SOURCE FACT.

---

## Comparison axes

Lifecycle ownership · state model · persistence · concurrency · failure behavior · operational cost · reversibility · upgrade sensitivity.

---

## Option A — Thin Observer Policy (TOP)

**Idea:** a normal plugin. `register(ctx)` closes **one** `Policy` over hooks and model-facing tools. Children are created only by native `delegate_task` / native lifecycle. The plugin never launches or cancels.

**Surfaces used (native):**

- hooks: `subagent_start`, `subagent_stop`, `pre_llm_call`, `pre_verify`
- tools: `list_supervised_children`, `child_status`, `verify_deliverable`, `outstanding_work`, `model_claim_done`

**State model:**

```
ChildRecord:
  identity: child_subagent_id | child_session_id | lost-*
  native_status: running | completed | error | interrupted | unknown_after_restart
  acceptance: PENDING | VERIFIED | REJECTED | UNSATISFIED | STALE
  awareness: LIVE | TERMINAL_SNAPSHOT | UNKNOWN
```

Native status and acceptance are independent fields.

**Persistence:** none required. Optional JSON dump of the *policy* (acceptance), never presented as live child control.

**Concurrency:** one `RLock` on the policy. Native runtime owns child threads.

**Failure behavior:**

- join gap → explicit `lost-*` record (F1)
- close → advisory; `pre_verify` only if files were edited
- restart → UNKNOWN for previously running rows
- model overclaim → recorded, not accepted

**Operational cost:** one plugin, no config beyond enable. No override flag.

**Reversibility:** disable plugin; native behavior unchanged.

**Upgrade sensitivity:** depends on hook payload stability. The start/stop asymmetry is already a risk (must keep the join fallback). Does not import private `delegate_tool` helpers.

**Prototype:** `prototype/option_a_thin_observer.py`

---

## Option B — Dual-Path Supervisor (DPS)

**Idea:** Option A **plus** model-facing wrappers around `ctx.subagent_lifecycle` (`spawn_supervised_child`, `lifecycle_status`, `cancel_supervised_child`). Native `delegate_task` remains.

**Extra state:** HMAC handles for *plugin-launched* children only.

**Persistence:** same optional policy snapshot. Handles are process-local (SOURCE FACT).

**Failure behavior additions:**

- spawn outside a parent turn → `NO_ACTIVE_PARENT` (honest)
- cancel of hook-only native children → `unknown_handle` (cannot be fixed without becoming a second authority)
- duplicate `correlation_id` → native error
- reconnect after restart → `RECONNECT_UNAVAILABLE`

**Operational cost:** higher. Operators must understand two spawn paths.

**Reversibility:** still a plugin, but models may start depending on `spawn_supervised_child`.

**Upgrade sensitivity:** public lifecycle contract v1 + hook payloads. Still no core fork.

**Prototype:** `prototype/option_b_dual_path.py`

---

## Option C — Lifecycle-owning override

**Idea:** replace `delegate_task` (tool override) so the plugin is the only launch path.

**Lifecycle ownership:** stolen from native. Violates the mission (“do not duplicate child lifecycle authority”) and the public API intent (“never import private delegation helpers”).

**Upgrade sensitivity:** extreme (`allow_tool_override`, builder internals, gateway interrupt demotion, async-delegation, TUI spawn events).

**Failure:** incomplete override leaks native children (MEASUREMENT: `OverrideSupervisor.diverged`).

**Reversibility:** poor.

**Prototype:** simulation only, `prototype/option_c_override_sim.py` — written to **fail** the cleanliness claim.

**Verdict preview:** REJECT.

---

## Option D — Durable reconnect supervisor (documented, not prototyped as a peer)

**Idea:** persist handles + HMAC secret and pretend `reconnect` works across process restart.

**Conflict with SOURCE FACT:** secret is process-local; reconnect is specified unavailable; `AGENTS.md` tells operators to use cron/terminal for durability.

**Verdict preview:** REJECT any durability *claim*. KEEP_EXPERIMENTAL for a clearly labeled acceptance-ledger snapshot (Option A optional dump).

---

## Head-to-head

| Axis | A Thin observer | B Dual-path | C Override |
|---|---|---|---|
| Lifecycle owner | native | native + plugin launch | plugin (attempted) |
| Terminal ≠ accepted | yes | yes | irrelevant / confused |
| Model-facing status | yes | yes + native handle status | yes, but split from native |
| Explicit verify | yes | yes | would reimplement |
| Unresolved-work honesty | advisory | advisory | tempted to hard-lock |
| Task-switch awareness | `pre_llm_call` | same | same if hooks still fire |
| Restart | UNKNOWN snapshot | UNKNOWN + dead handles | false LIVE risk |
| Concurrent children | observe | observe + launch | two registries |
| Ops cost | lowest | medium | high |
| Reversibility | highest | high | low |
| Upgrade sensitivity | hook payloads | hooks + lifecycle v1 | core |
| Extra failure surface | join gap | + spawn-outside-turn, cancel illusion | duplicate authority |

---

## Why A and B were prototyped

Mission: “strongest two”, “prefer plugin-normal paths”, “minimal thin-plugin option” included.

C is the obvious “more control” temptation; it is simulated only to produce a negative result rather than a fake third implementation.

---

## Preferred direction (still a PROPOSAL)

Option A as the default adoption target, with Option B’s launch wrappers left experimental and unused unless a plugin *must* spawn (and then only through `SubagentLifecycleService`, never by overriding `delegate_task`).
