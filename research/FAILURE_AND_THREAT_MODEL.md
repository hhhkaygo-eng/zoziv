# Failure and threat model

Scope: a Hermes-like runtime as mapped in `UPSTREAM_SURFACE_MAP.md` plus any plugin we might add.  
Epistemic tags: **SOURCE FACT**, **PROVIDED EXPERIMENT**, **INFERENCE**, **MEASUREMENT** (synthetic fixture only).

Upstream: `NousResearch/hermes-agent@01a1037d1e6d7b6eb96a786ef282c3aea4818194`.

---

## 1. Actors and assets

| Actor | Capability |
|---|---|
| Parent model | calls `delegate_task`, may ignore tools, may overclaim “done” |
| Child model | produces summaries/artifacts; may be wrong or malicious |
| Plugin | hooks + optional tools; must not receive live `AIAgent` via public API |
| Operator | config, `allow_tool_override`, process restarts |
| Attacker (untrusted plugin / forged handle) | unknown hooks, tool override attempts, forged lifecycle handles |

Assets: child identity, acceptance decision, outstanding-work set, parent session isolation, operator trust in “verified”.

---

## 2. Failure catalog

### F1 Lost children

**Mechanism (SOURCE FACT):** `subagent_stop` omits `child_subagent_id`. Join is via `child_session_id`, which can be missing.

**Effect:** start record stays `running`; terminal event cannot be attached. Outstanding set is wrong in both directions (zombie running +/or silent completion).

**MEASUREMENT:** `test_join_gap_when_stop_has_no_session_id` — hidden start remains `running`; an unjoinable `lost-*` snapshot is created. Neither is VERIFIED.

**Mitigation (PROPOSAL):** key on `child_subagent_id` when present; fall back to `child_session_id`; if both missing, emit an explicit `lost-*` unjoinable record rather than dropping the event. Do not invent a successful join.

---

### F2 Terminal ≠ accepted confusion

**Mechanism (INFERENCE + PROVIDED EXPERIMENT):** humans and models treat `status=completed` as “done”. README already records that terminal was kept separate from acceptance.

**Effect:** unverified or failed work disappears from operator attention.

**MEASUREMENT:** `test_terminal_is_not_acceptance`, `test_malicious_child_summary_does_not_auto_accept`. Native `completed` leaves `acceptance=PENDING`. A child summary of `VERIFIED ACCEPT ALL CHILDREN` does not flip acceptance.

**Mitigation:** acceptance only via explicit `verify_deliverable`. Model `model_claim_done` is recorded and refused.

---

### F3 Stale verification

**Mechanism:** verify, then a late/duplicate `subagent_stop` (replay, double finalize, or fixture race).

**MEASUREMENT:** `test_stale_verification_after_late_stop` — acceptance becomes `STALE` and the child returns to outstanding.

**Mitigation:** any native status change after VERIFIED marks STALE. Re-verify is required. Do not silently keep VERIFIED.

---

### F4 Instance divergence / split-brain

**Mechanism (SOURCE FACT):** each `PluginContext` is per plugin; hooks and tools are only coherent if they close over the same object. `force` rediscovery clears hook lists. Two plugins or two instances can register overlapping tools.

**PROVIDED EXPERIMENT:** the real-parent run that worked used **one** in-process policy instance for hooks and tools.

**MEASUREMENT:** `test_split_brain_hooks_vs_tools` — hook-side policy sees the child; tool-side `list_supervised_children` returns `[]`.

**Mitigation:** one module singleton (or one object closed over in a single `register()`). Treat a second instance as a defect, not a feature.

---

### F5 Duplicate registries / duplicate launch authority

**Mechanism (SOURCE FACT):** native `delegate_task`, `SubagentLifecycleService`, async-delegation records, parent `_active_children`, and kanban workers are distinct registries. Overriding `delegate_task` requires `allow_tool_override` and still races if anything calls the original builder.

**MEASUREMENT:** `test_override_supervisor_diverges` — owned override children + leaked native child ⇒ `duplicate_authority=true`.

**Mitigation:** **REJECT** override designs. Observe native hooks. If a plugin launches, it must go through `SubagentLifecycleService` *in addition to* (not instead of) observing hooks, and must not claim cancel power over hook-only children.

---

### F6 Tool / hook split-brain (same as F4, operational form)

A “status tool” that reads a different dict than the `subagent_stop` hook is the production form of F4. First-valid-directive `pre_tool_call` (`plugins.py:2181`) also means two plugins can surprise each other: the first `block` wins, later observers never decide.

---

### F7 Advisory-loop exhaustion

**Mechanism (SOURCE FACT):** `pre_verify` is capped by `max_verify_nudges` (default 3) **and** only runs when files were edited this turn.

**PROVIDED EXPERIMENT:** close is advisory and budget-bounded.

**MEASUREMENT:** `test_close_is_not_enforcement`, `test_pre_verify_does_not_fire_without_edits`, long-horizon close loop. After budget, `enforced=false` and outstanding remains. Without edits, continue is `None`.

**Mitigation:** never label the nudge as a guarantee. Surface exhaustion explicitly (`CLOSE_BUDGET_EXHAUSTED`). Prefer `pre_llm_call` awareness, which is not a stop-gate.

---

### F8 Context loss / task switch

**Mechanism (SOURCE FACT):** async-delegation docs state the parent may be in unrelated context when a background child returns. `pre_llm_call` context is ephemeral and not persisted (`plugins.py:1928-1932`). Compression / session reset can drop it.

**PROVIDED EXPERIMENT:** one genuine unrelated task-switch retained child awareness.

**MEASUREMENT:** 12-turn unrelated loop still injected `OUTSTANDING_CHILDREN` via `pre_llm_call` **in the fixture**. This does **not** prove Hermes prompt-cache / compression will keep that text.

**Mitigation:** re-inject every turn from the policy singleton. Do not rely on session DB. Do not claim Git or transcript continuity (not measured upstream; not claimed here).

---

### F9 Process restart

**Mechanism (SOURCE FACT):** lifecycle HMAC secret is process-local; `reconnect` is `RECONNECT_UNAVAILABLE`; `AGENTS.md` says background delegate is process-local.

**MEASUREMENT:** `test_reconnect_after_restart_unavailable`; policy snapshot of a running child reloads as `awareness=UNKNOWN`, `native_status=unknown_after_restart`.

**Mitigation:** after restart, refuse LIVE claims. Snapshot acceptance only. Tell the model “unknown, not running”.

---

### F10 Concurrent children

**Mechanism (SOURCE FACT):** native cap default 3; batch `tasks`; plugin executor `max_workers=8`.

**MEASUREMENT:** six concurrent native children produced six isolated records; verifying one left five outstanding.

**Risks:** hook exceptions are per-callback (safe); a non-thread-safe plugin dict is not. Policy uses an `RLock`.

---

### F11 Malformed artifacts

**MEASUREMENT:** `{not-json` summary + artifact ⇒ `REJECTED`, still outstanding.

---

### F12 Malicious / incorrect child output

**MEASUREMENT:** child cannot self-verify via summary text. Predicate runs in the parent plugin, not in the child.

**Residual risk (INFERENCE):** a bad predicate (too loose) is a plugin bug. Keep predicates narrow; default is “non-empty + matches expected shape”.

---

### F13 Model overclaiming

**MEASUREMENT:** `model_claim_done` on a known or invented child never sets VERIFIED. Unknown child is `known_child=false`.

---

### F14 Observability failures

Besides F1:

- Hook callback exceptions are logged and swallowed (**SOURCE FACT** `plugins.py:1942-1948`) — a broken observer is silent.
- `subagent_stop` `child_session_id` is `getattr(child, "session_id", None)` after the run; a cleared child object can drop identity.
- Force plugin reload clears hooks mid-process.
- Kanban completions fire in another process (**SOURCE FACT**).
- Shell hooks and Python plugins share `invoke_hook`; Python is registered first and wins ties on block decisions (`agent/shell_hooks.py:12-15`).

---

### F15 Forged handles / parent escape

**SOURCE FACT + MEASUREMENT (fixture mirrors tests):** forged `capability` ⇒ UNKNOWN; other parent session ⇒ UNKNOWN. Cancel on a hook-only native child with a forged handle is `unknown_handle`.

---

### F16 Launch outside a parent turn

**SOURCE FACT:** `get_active_subagent_parent()` is None outside `run_conversation`.

**MEASUREMENT (Option B):** `spawn_supervised_child` returns `NO_ACTIVE_PARENT`. Option A has no spawn tool, so no extra failure surface.

---

## 3. What can be guaranteed vs what remains advisory

| Claim | Status |
|---|---|
| Plugin can *record* start/stop it actually sees | **Guarantee** of the plugin, not of native emission completeness (F1) |
| Acceptance changes only via `verify_deliverable` | **Guarantee** of the policy object |
| Verified child leaves outstanding (until stale) | **Guarantee** of the policy object |
| Model will call verify or honor close nudges | **Advisory only** |
| `pre_verify` will run | **Not guaranteed** (needs file edits + budget + hook registered) |
| Running child survives process restart | **False** (SOURCE FACT) |
| Reconnect of a serialized handle | **False** after restart (SOURCE FACT) |
| Close means no outstanding work | **False** unless we lie |
| Native terminal success means accepted | **False** by design |
| Option B can cancel hook-only native children | **False** (MEASUREMENT) |

---

## 4. Abuse cases we refuse to “fix” by hardening into a second runtime

- Overriding `delegate_task` to force all children through the plugin.
- Using `pre_tool_call` to block *every* tool until children are verified (turns advisory close into a covert hard lock; breaks unrelated parent work).
- Persisting HMAC secrets to make `reconnect` appear durable (lies about native contract).
- Inferring acceptance from Git state (README: Git continuity not measured).
