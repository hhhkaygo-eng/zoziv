"""Head-to-head comparison used by RESULTS.md.

Runs the same scenario pack against Option A and Option B and records
structured verdicts. This is measurement of the fixture, not of SATRAP.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from prototype.hermes_fixture import (
    FakeParent,
    PluginContext,
    SubagentHandle,
    bind_subagent_parent,
    native_delegate_task,
    new_isolated_world,
)
from prototype.option_a_thin_observer import register as register_a
from prototype.option_b_dual_path import register as register_b
from prototype.policy import reset_shared_policy


SCENARIOS = [
    "concurrent_children",
    "unrelated_task_switch",
    "failed_deliverable",
    "verified_removed",
    "close_unresolved_no_edits",
    "close_unresolved_with_edits",
    "spawn_outside_turn",
]


def _world(option: str):
    mgr = new_isolated_world()
    reset_shared_policy()
    ctx = PluginContext(mgr, option)
    pol = register_a(ctx) if option == "A" else register_b(ctx)
    parent = FakeParent(f"parent-{option}")
    return mgr, ctx, pol, parent


def run_pack(option: str) -> Dict[str, Any]:
    results: Dict[str, Any] = {"option": option, "scenarios": {}}
    mgr, ctx, pol, parent = _world(option)

    ids = [native_delegate_task(parent, f"c{i}")["subagent_id"] for i in range(4)]
    results["scenarios"]["concurrent_children"] = {
        "n": len(pol.list_children()),
        "pass": len(pol.list_children()) == 4,
    }

    chunks = mgr.collect_pre_llm_context(topic="unrelated")
    results["scenarios"]["unrelated_task_switch"] = {
        "aware": any("OUTSTANDING_CHILDREN" in c for c in chunks),
        "pass": any("OUTSTANDING_CHILDREN" in c for c in chunks),
    }

    failed = native_delegate_task(parent, "fail", fail=True)["subagent_id"]
    v = mgr.call_tool("verify_deliverable", child_key=failed, artifact="nope")
    results["scenarios"]["failed_deliverable"] = {
        "acceptance": v.get("acceptance"),
        "pass": v.get("acceptance") == "UNSATISFIED",
    }

    ok = native_delegate_task(parent, "ok")["subagent_id"]
    v2 = mgr.call_tool("verify_deliverable", child_key=ok, artifact="artifact:ok")
    still = {x["child_key"] for x in pol.outstanding()}
    results["scenarios"]["verified_removed"] = {
        "removed": ok not in still,
        "pass": ok not in still and v2.get("ok") is True,
    }

    native_delegate_task(parent, "open")
    no_edit = mgr.get_pre_verify_continue_message(edited_paths=[], attempt=0)
    results["scenarios"]["close_unresolved_no_edits"] = {
        "nudge": no_edit,
        "pass": no_edit is None,  # honest: native gate does not fire
    }
    with_edit = mgr.get_pre_verify_continue_message(edited_paths=["a.py"], attempt=0)
    results["scenarios"]["close_unresolved_with_edits"] = {
        "nudge": with_edit is not None,
        "pass": with_edit is not None,
        "enforced": False,
    }

    spawn = None
    if option == "B":
        spawn = mgr.call_tool("spawn_supervised_child", goal="outside")
        results["scenarios"]["spawn_outside_turn"] = {
            "ok": spawn.get("ok"),
            "pass": spawn.get("ok") is False,  # honest failure
        }
    else:
        results["scenarios"]["spawn_outside_turn"] = {
            "ok": None,
            "pass": True,
            "note": "A does not offer spawn; no extra failure surface",
        }

    results["all_pass"] = all(s["pass"] for s in results["scenarios"].values())
    results["child_count"] = len(pol.list_children())
    return results


class CompetingTests(unittest.TestCase):
    def test_both_packs(self) -> None:
        a = run_pack("A")
        b = run_pack("B")
        self.assertTrue(a["all_pass"], a)
        self.assertTrue(b["all_pass"], b)
        # A has no spawn failure surface; B honestly fails spawn outside a turn
        self.assertIsNone(a["scenarios"]["spawn_outside_turn"]["ok"])
        self.assertFalse(b["scenarios"]["spawn_outside_turn"]["ok"])


def main() -> int:
    report = {"A": run_pack("A"), "B": run_pack("B")}
    print(json.dumps(report, indent=2))
    return 0 if report["A"]["all_pass"] and report["B"]["all_pass"] else 1


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--json":
        raise SystemExit(main())
    unittest.main()
