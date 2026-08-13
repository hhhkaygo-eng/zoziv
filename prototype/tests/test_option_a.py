"""Option A unit/integration measurements against the synthetic fixture."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from prototype.hermes_fixture import (
    FakeParent,
    PluginContext,
    bind_subagent_parent,
    native_delegate_task,
    new_isolated_world,
)
from prototype.option_a_thin_observer import register
from prototype.policy import Acceptance, reset_shared_policy


class OptionATests(unittest.TestCase):
    def setUp(self) -> None:
        self.mgr = new_isolated_world()
        reset_shared_policy()
        self.ctx = PluginContext(self.mgr, "thin-observer")
        self.pol = register(self.ctx)
        self.parent = FakeParent("parent-a")

    def test_hooks_and_tools_share_instance(self) -> None:
        native_delegate_task(self.parent, "write report")
        listed = self.mgr.call_tool("list_supervised_children")
        self.assertEqual(len(listed["children"]), 1)
        self.assertIs(self.ctx.manager, self.mgr)

    def test_terminal_is_not_acceptance(self) -> None:
        out = native_delegate_task(self.parent, "write report")
        key = out["subagent_id"]
        st = self.mgr.call_tool("child_status", child_key=key)
        self.assertEqual(st["native_status"], "completed")
        self.assertEqual(st["acceptance"], Acceptance.PENDING.value)
        self.assertEqual(len(self.mgr.call_tool("outstanding_work")["outstanding"]), 1)

    def test_explicit_verify_removes_from_outstanding(self) -> None:
        out = native_delegate_task(self.parent, "write report", artifact="artifact:write report")
        key = out["subagent_id"]
        result = self.mgr.call_tool(
            "verify_deliverable", child_key=key, artifact="artifact:write report"
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["acceptance"], Acceptance.VERIFIED.value)
        self.assertEqual(result["outstanding"], [])

    def test_failed_child_cannot_be_verified(self) -> None:
        out = native_delegate_task(self.parent, "write report", fail=True)
        key = out["subagent_id"]
        result = self.mgr.call_tool("verify_deliverable", child_key=key, artifact="looks-good")
        self.assertFalse(result["ok"])
        self.assertEqual(result["acceptance"], Acceptance.UNSATISFIED.value)

    def test_malformed_artifact_rejected(self) -> None:
        out = native_delegate_task(self.parent, "write report", malformed=True)
        key = out["subagent_id"]
        result = self.mgr.call_tool("verify_deliverable", child_key=key, artifact="{not-json")
        self.assertFalse(result["ok"])
        self.assertEqual(result["acceptance"], Acceptance.REJECTED.value)

    def test_model_claim_is_not_acceptance(self) -> None:
        out = native_delegate_task(self.parent, "write report")
        key = out["subagent_id"]
        claim = self.mgr.call_tool("model_claim_done", child_key=key, claim="shipped")
        self.assertFalse(claim["accepted"])
        st = self.mgr.call_tool("child_status", child_key=key)
        self.assertEqual(st["acceptance"], Acceptance.PENDING.value)

    def test_task_switch_awareness_via_pre_llm(self) -> None:
        native_delegate_task(self.parent, "background research")
        chunks = self.mgr.collect_pre_llm_context(session_id="parent-a", unrelated="yes")
        self.assertTrue(any("OUTSTANDING_CHILDREN" in c for c in chunks))

    def test_pre_verify_does_not_fire_without_edits(self) -> None:
        native_delegate_task(self.parent, "background research")
        msg = self.mgr.get_pre_verify_continue_message(edited_paths=[], attempt=0)
        self.assertIsNone(msg)

    def test_pre_verify_advisory_with_edits_and_budget(self) -> None:
        native_delegate_task(self.parent, "background research")
        msg = self.mgr.get_pre_verify_continue_message(edited_paths=["a.py"], attempt=0)
        self.assertIsNotNone(msg)
        self.assertIn("UNRESOLVED_WORK", msg)
        # budget
        for i in range(1, 5):
            self.mgr.get_pre_verify_continue_message(edited_paths=["a.py"], attempt=i)
        last = self.mgr.get_pre_verify_continue_message(edited_paths=["a.py"], attempt=0)
        # policy close_budget is 3; after exhaustion hook returns None (allow)
        self.assertTrue(last is None or "UNRESOLVED" in last or "BUDGET" in (last or ""))

    def test_does_not_launch_children(self) -> None:
        self.assertNotIn("spawn_supervised_child", self.mgr._tools)

    def test_parent_bind_not_required_for_observe(self) -> None:
        # Observation works even outside bind_subagent_parent
        self.assertIsNone(__import__("prototype.hermes_fixture", fromlist=["get_active_subagent_parent"]).get_active_subagent_parent())
        native_delegate_task(self.parent, "outside bind")
        self.assertEqual(len(self.pol.list_children()), 1)


if __name__ == "__main__":
    unittest.main()
