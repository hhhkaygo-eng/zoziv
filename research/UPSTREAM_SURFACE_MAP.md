# Upstream surface map

**Upstream ref (SOURCE FACT):** `NousResearch/hermes-agent@01a1037d1e6d7b6eb96a786ef282c3aea4818194`  
**Sandbox start ref (SOURCE FACT):** `nazarenkovladyslav05-byte/zoziv@450200bab524bd9be4d120f55652fa2dfbfba3ad`  
**Method:** public checkout of the pinned Hermes tree only. No private SATRAP/Workbench/Beyond/ZENITH source was opened.

Legend: **SOURCE FACT** = text/behavior in that commit. **INFERENCE** = our reading. **PROPOSAL** = not upstream.

---

## 1. Plugin registration is the supported extension path

**SOURCE FACT** (`hermes_cli/plugins.py:1-32`, `:1343-1393`):

Plugins load from four sources, later sources win on name collision:

1. bundled `<repo>/plugins/<name>/`
2. user `~/.hermes/plugins/<name>/`
3. project `./.hermes/plugins/<name>/` (opt-in `HERMES_ENABLE_PROJECT_PLUGINS`)
4. pip entry points `hermes_agent.plugins`

A directory plugin needs `plugin.yaml` plus `__init__.py` with `register(ctx)`.

**SOURCE FACT** (`hermes_cli/plugins.py:342-387`, `:413-468`, `:1180-1195`):

`PluginContext` is the facade. It exposes:

| Primitive | What it does | Authority |
|---|---|---|
| `register_hook(name, cb)` | appends to process-global hook lists | observer, plus a few directive-capable hooks |
| `register_tool(...)` | `tools.registry.register(...)` | model-facing; override of built-ins is gated |
| `subagent_lifecycle` | lazy `SubagentLifecycleService(get_active_subagent_parent)` | plugin-safe launch/status/wait/cancel/result/reconnect |
| `register_middleware` | separate from observer hooks | behavior-changing |
| `inject_message` | CLI-only | not a child-lifecycle API |

**SOURCE FACT** (`plugins.py:1186-1194`): unknown hook names warn **and are still stored**.

**SOURCE FACT** (`plugins.py:2054-2059`): `PluginManager` is a process singleton.

**SOURCE FACT** (`plugins.py:1314-1325`): `discover_and_load(force=True)` **clears** hooks, middleware, plugin tool names, skills, aux tasks. It does **not** mention the subagent lifecycle registry.

**INFERENCE:** a supervision design that registers through `register(ctx)` is the plugin-normal path. A core fork of `delegate_tool.py` / `conversation_loop.py` is not.

---

## 2. Native hooks relevant to supervision

**SOURCE FACT** (`plugins.py:135-218` `VALID_HOOKS`). The child- and close-adjacent subset:

| Hook | Emission site | Return contract |
|---|---|---|
| `subagent_start` | `tools/delegate_tool.py:1602-1615` (child build) | observer |
| `subagent_stop` | `tools/delegate_tool.py:2718-2729` (finalize) | observer |
| `pre_tool_call` | `model_tools.py` via `resolve_pre_tool_block` (`plugins.py:2252-2274`) | first valid `{action: block\|approve}` wins |
| `post_tool_call` | `model_tools.py:1069+` | observer |
| `pre_llm_call` | conversation loop | optional `{context: ...}` injected into **user** message, ephemeral, not persisted (`plugins.py:1922-1932`) |
| `pre_verify` | `conversation_loop.py:7097-7124` via `get_pre_verify_continue_message` | first `{action: continue\|block, message}` keeps the turn going |
| `on_session_start` / `on_session_end` / `on_session_finalize` / `on_session_reset` | session/turn lifecycle | mostly observer |
| `pre_approval_request` / `post_approval_response` | `tools/approval.py` | **observers only; cannot veto** (`plugins.py:180-182`) |

### 2.1 Identity payload asymmetry (load-bearing)

**SOURCE FACT** `subagent_start` kwargs (`delegate_tool.py:1604-1613`):

- `parent_session_id`, `parent_turn_id`, `parent_subagent_id`
- `child_session_id`, **`child_subagent_id`**, `child_role`, `child_goal`

**SOURCE FACT** `subagent_stop` kwargs (`delegate_tool.py:2718-2729` and `agent/shell_hooks.py:96-104`):

- `parent_session_id`, `parent_turn_id`
- `child_session_id` (from the live child object; may be missing)
- `child_role`, `child_summary`, `child_status`, `tool_call_history`, `duration_ms`
- **no `child_subagent_id`**

**INFERENCE:** a plugin that keys records on `child_subagent_id` at start cannot join a stop event unless `child_session_id` is present and stable. This is a native observability gap, not a plugin bug.

### 2.2 `pre_verify` is not a general close gate

**SOURCE FACT** (`conversation_loop.py:7102-7109`):

```
if _edited and has_hook("pre_verify") and _attempt < max_verify_nudges():
```

`_edited` is `agent._turn_file_mutation_paths`. No file edits this turn → hook is **not invoked**.

**SOURCE FACT** (`agent/verify_hooks.py:21`, `:35-42`): `DEFAULT_MAX_VERIFY_NUDGES = 3`, config `agent.max_verify_nudges`.

**INFERENCE:** using `pre_verify` to hold a parent that has unresolved children only works when the parent also mutated files this turn, and only up to the nudge budget. After that the native loop finishes. This is advisory and budget-bounded.

### 2.3 `pre_tool_call` can hard-block a tool, not a turn

**SOURCE FACT** (`plugins.py:2134-2146`, `:2281-2282`): `{action: "block", message}` becomes the tool result. First valid directive wins. Hook exceptions are swallowed (`plugins.py:1942-1948`).

**INFERENCE:** a plugin can stop `delegate_task` or a hypothetical close tool. It cannot stop the model from emitting a final assistant message with no tool call. Blocking a tool is enforcement of **that tool**, not of “session close”.

---

## 3. Child lifecycle authorities (there are several)

### 3.1 Model-facing `delegate_task`

**SOURCE FACT** (`AGENTS.md:983-1014`, `tools/delegate_tool.py`):

- Single `goal` or batch `tasks`
- `role=leaf` (default) cannot nest `delegate_task`; `orchestrator` can, gated by `delegation.orchestrator_enabled`, depth `delegation.max_spawn_depth` (default 2)
- Concurrency `delegation.max_concurrent_children` (default 3)
- `background=true` detaches onto `tools/async_delegation.py`
- **Durability:** “background `delegate_task` is detached from the current turn but still process-local. For work that must survive process restart, use `cronjob` or `terminal(background=True, notify_on_complete=True)`.”

**SOURCE FACT** (`delegate_tool.py:1585-1591`, `:2593-2600`): live children sit on `parent._active_children` (lock if present).

**SOURCE FACT** (`gateway/run.py:8503-8854` area): gateway demotes interrupt→queue when `_agent_has_active_subagents` is true so a follow-up does not kill in-flight children.

### 3.2 Public plugin API `SubagentLifecycleService`

**SOURCE FACT** (`agent/subagent_lifecycle.py`):

| Item | Value |
|---|---|
| Contract version | `PUBLIC_CONTRACT_VERSION = 1` (`:26`) |
| Terminal retention | 3600s (`:31`) |
| Registry | process-local `_REGISTRY` (`:150-165`) |
| HMAC secret | `secrets.token_bytes(32)` at import (`:166`) — **not persisted** |
| Launch | `_build_child_preserving_parent_tools` then `_run_child_lifecycle` (`:220-236`, `:415-417`) |
| Parent bind | `bind_subagent_parent` ContextVar; `AIAgent.run_conversation` wraps the turn (`run_agent.py:7848`) |
| Launch without parent | `SubagentLifecycleError("No active Hermes parent session is available.")` (`:200-203`) |
| Duplicate `correlation_id` | error (`:213-216`) |
| Rejected request fields | `timeout_seconds`, `working_directory`, `blocked_tools` (`:506-517`) |
| Toolset widening | rejected if not subset of parent (`:526-540`) |
| Cancel | cooperative `request_hard_interrupt` (`:292-320`) |
| Reconnect | connected only if the in-memory record still exists (`:338-345`); docstring (`:189-192`) says serialized handles **cannot** reconnect after restart |
| Forged capability / other parent | `UNKNOWN` (`tests/agent/test_subagent_lifecycle.py:72-82`) |
| Handle validation | type-strict + HMAC + parent session match (`:347-387`) |
| Result hash | SHA-256 of serialized result (`:464-470`) |

**SOURCE FACT** (`subagent_lifecycle.py:2756-2772` via `_run_child_lifecycle`): plugin-launched children still run the **same** finalize path as `delegate_task` (hooks + cost rollup). They are not a second runtime.

**INFERENCE:** the public lifecycle API is a plugin-safe *handle* over native construction, not a competing orchestrator. It still requires an active parent turn. It still does not survive process restart.

### 3.3 Async delegation registry

**SOURCE FACT** (`tools/async_delegation.py:1-34`, `:72-86`, `:119-145`):

- Separate module-level daemon pool + in-memory `_records`
- Completions go through `process_registry.completion_queue` as a **new turn** when idle
- SQLite `async_delegations` table in `~/.hermes/state.db` for undelivered completions
- Stale monitor is progress-based, not a wall-clock kill of healthy long work

**INFERENCE:** completion *delivery* has more durability than `SubagentLifecycleService` handles. Child *execution* is still in-process. This is not a general supervision ledger and has no acceptance/verification state.

### 3.4 Kanban workers

**SOURCE FACT** (`plugins.py:193-209`, kanban docs): workers are **separate processes** (`hermes -p <profile> chat -q`). `kanban_task_claimed` fires in the dispatcher; `kanban_task_completed` fires in the worker. Scratch artifacts require explicit `kanban_complete(artifacts=...)`.

**INFERENCE:** kanban is a different lifecycle authority (process-isolated). A thin in-process observer plugin will **not** automatically see kanban children unless it also hooks kanban events, and even then the hook runs in a different process than the parent chat.

---

## 4. Close / stop / verification (what can actually be guaranteed)

There is **no** model-facing universal `close()` tool whose success means “no outstanding children”.

What exists:

| Mechanism | Guarantee? |
|---|---|
| Model stops generating | none about children |
| `pre_verify` continue | advisory, file-edit gated, `max_verify_nudges` |
| verify-on-stop (`agent/verification_stop.py`) | advisory evidence nudge for **code edits**, not children |
| `pre_tool_call` block | hard for that tool call only |
| `on_session_end` | after the fact, observer |
| Gateway interrupt demotion | protects in-flight `delegate_task`, not acceptance |

**PROVIDED EXPERIMENT** (README, treat as given, not re-measured here):

- current measured close behavior is advisory and budget-bounded, not universal hard enforcement
- explicit deliverable verification changed policy state pending→verified and removed the child from outstanding work
- terminal child state was kept separate from deliverable acceptance
- hooks and tools shared the same in-process policy instance
- one genuine unrelated task-switch retained child awareness
- Git continuity was **not** cleanly measured

**INFERENCE:** the README baseline already rejects treating close as enforcement and already requires terminal ≠ accepted. Our prototypes treat those as constraints, not findings we invented.

---

## 5. What a plugin must not do (upstream intent)

**SOURCE FACT** (`agent/subagent_lifecycle.py:1-6`, `:218-220`):

> “This module deliberately exposes immutable contracts, not `AIAgent` objects.”  
> “Delegate construction remains internal so plugin code never imports private delegation helpers or manipulates the active-child registry.”

**SOURCE FACT** (`plugins.py:427-448`): overriding a built-in tool from a non-bundled plugin requires `plugins.entries.<id>.allow_tool_override: true`.

**INFERENCE:** replacing `delegate_task` is a privileged, upgrade-sensitive act and creates a second launch authority unless the override is total and perfect. The mission forbids silently duplicating child lifecycle authority.

---

## 6. Persistence / Git

**SOURCE FACT:** lifecycle HMAC secret and `_REGISTRY` are process-local. `reconnect` after restart is specified as unavailable.

**SOURCE FACT:** async delegation persists *completion rows*, not live children.

**PROVIDED EXPERIMENT:** Git continuity was not cleanly measured.

**PROPOSAL (not claimed):** a plugin may snapshot its own acceptance ledger to disk. That snapshot cannot resurrect native running children.

---

## 7. Mapping to supervision requirements

| Requirement | Native primitive | Gap |
|---|---|---|
| Preserve native lifecycle authority | `delegate_task` + `SubagentLifecycleService` over the same builder | do not override |
| Model-facing status | none first-class for “accepted vs terminal” | plugin tools |
| Explicit deliverable verification | none on children (code verify-on-stop is different) | plugin policy |
| Honest unresolved work | `pre_llm_call` context; incomplete `pre_verify` | plugin must not overclaim |
| Awareness across task switches | async-delegation completion block; gateway interrupt demotion | no acceptance ledger; start/stop identity gap |
| Process restart | async completion SQLite; lifecycle reconnect unavailable | running children die |
| Concurrent children | native cap + `_active_children` | observer must be thread-safe |

This map is the constraint set for `ARCHITECTURE_OPTIONS.md`.
