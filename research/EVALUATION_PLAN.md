# Evaluation plan

**What these evals are:** executable scenarios against a *synthetic* Hermes fixture (`prototype/hermes_fixture.py`) that encodes cited SOURCE FACTs.

**What they are not:** a live Hermes parent, a SATRAP run, a Workbench replay, or evidence of production acceptance.

If a claim cannot be demonstrated here, it is downgraded in `RESULTS.md`.

---

## Fixture fidelity (what was copied vs invented)

Copied as SOURCE FACT encodings:

- hook names and isolation
- `subagent_start` includes `child_subagent_id`; `subagent_stop` does not
- `pre_verify` requires file edits + `max_verify_nudges`
- `pre_tool_call` first valid block wins
- `pre_llm_call` context injection
- `SubagentLifecycleService` parent bind, HMAC handles, unknown forged handles, parent isolation, no per-launch timeout / cwd / blocked_tools, reconnect only if in-memory
- process restart wipes registry and rotates HMAC secret

Invented (fixture-only, labeled MEASUREMENT):

- child run is a short sleep, not an LLM
- artifact predicate is a tiny string check
- no prompt cache, no compression, no SQLite session DB
- Git is not simulated (README: not cleanly measured; we refuse a fake Git eval)

---

## Required scenarios (mission §5)

| # | Scenario | Tests |
|---|---|---|
| 1 | Multiple concurrent children | `test_concurrent_children_isolated_records`, competing pack |
| 2 | Unrelated parent work / task switch | `test_unrelated_parent_work_retains_child_awareness` (12 turns) |
| 3 | Failed / unsatisfied deliverables | `test_failed_child_cannot_be_verified`, `test_failed_and_unsatisfied_remain_visible` |
| 4 | Verified children leave outstanding | `test_explicit_verify_removes_from_outstanding`, long-horizon stay-gone |
| 5 | Runtime restart | `test_runtime_restart_cannot_honestly_claim_running_liveness`, Option B handle reconnect |
| 6 | Close attempts with unresolved work | `test_close_attempts_with_unresolved_work_remain_advisory`, `test_close_is_not_enforcement` |

## Additional adversarial cases

| Case | Why |
|---|---|
| Join gap (no session id on stop) | native payload asymmetry |
| Split-brain hook vs tool instances | README success condition inverted |
| Stale verify after late stop | replay / double finalize |
| Model overclaim / unknown child | F13 |
| Malformed artifact | F11 |
| Malicious self-verifying summary | F12 |
| Forged handle cancel | F15 |
| Spawn outside parent turn (B) | F16 |
| Duplicate correlation_id (B) | native contract |
| Override supervisor leak (C) | duplicate authority |

---

## Competing protocol

`prototype/tests/test_competing.py` runs the same seven-scenario pack on A and B.

A “pass” means the option is *honest*, not that it enforced the model.

Example: `close_unresolved_no_edits` passes only if the option **does not** pretend `pre_verify` fired.

---

## How to run

See `research/REPRODUCIBILITY.md`. Command:

```bash
PYTHONPATH=. python3 prototype/run_evals.py
```

---

## Decision rule used after evals

- If A and B both pass the honesty pack, prefer the smaller surface (A).
- If B uniquely solves a required scenario *without* lying, consider ADOPT_WITH_GUARDRAILS for that primitive only.
- If a primitive requires a core fork or override to “work”, REJECT.
- Negative results are published, not deleted.
