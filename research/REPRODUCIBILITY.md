# Reproducibility

## Inputs

| Item | Value |
|---|---|
| Sandbox repo start | `nazarenkovladyslav05-byte/zoziv@450200bab524bd9be4d120f55652fa2dfbfba3ad` |
| Upstream Hermes | `https://github.com/NousResearch/hermes-agent` @ `01a1037d1e6d7b6eb96a786ef282c3aea4818194` |
| Private SATRAP / Workbench / Beyond / ZENITH | **not used** |
| Network services / credentials | **not used** by evals |

## Environment

- Python 3.10+ (stdlib only: `unittest`, `json`, `hashlib`, `hmac`, `threading`)
- No `pip install` required for `prototype/`

## Run evals

From the repository root:

```bash
PYTHONPATH=. python3 prototype/run_evals.py
```

or:

```bash
PYTHONPATH=. python3 -m unittest discover -s prototype/tests -v
```

Expected: 36 tests, 0 failures. Writes `prototype/last_eval.json`.

## Inspect upstream yourself

```bash
git clone https://github.com/NousResearch/hermes-agent.git
cd hermes-agent
git checkout 01a1037d1e6d7b6eb96a786ef282c3aea4818194
```

Cited files: `hermes_cli/plugins.py`, `agent/subagent_lifecycle.py`, `tools/delegate_tool.py`, `tools/async_delegation.py`, `agent/conversation_loop.py` (pre_verify gate ~7109), `agent/verify_hooks.py`, `run_agent.py` (`bind_subagent_parent`), `tests/agent/test_subagent_lifecycle.py`, `AGENTS.md` (delegation section).

## Epistemic rule

Re-running evals reproduces **MEASUREMENTs of the fixture**. It does not reproduce the README’s real-parent experiment and does not validate private systems.
