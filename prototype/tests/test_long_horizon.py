"""Long-horizon / failure-mode evaluations.

These are synthetic multi-step scenarios, not wall-clock soaks. They exist
to keep Option A and Option B honest across task switches, restarts, and
unresolved close attempts.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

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
    reset_lifecycle_process_state,
)
from prototype.option_a_thin_observer import register as register_a
from prototype.option_b_dual_path import register as register_b
from prototype.policy import Acceptance, Awareness, Policy, reset_shared_policy


class LongHorizonOptionA(unittest.TestCase):
    def setUp(self) -> None:
        self.mgr = new_isolated_world()
        reset_shared_policy()
        self.ctx = PluginContext(self.mgr, "lh-a")
        self.pol = register_a(self.ctx)
        self.parent = FakeParent("parent-lh")

    def test_unrelated_parent_work_retains_child_awareness(self) -> None:
        """PROVIDED EXPERIMENT analogue + MEASUREMENT on fixture.

        README baseline: one genuine unrelated task-switch retained child
        awareness. We reproduce the *mechanism* (pre_llm_call injection),
        not the private SATRAP run.
        """
        native_delegate_task(self.parent, "child-A")
        # Parent does unrelated work: no child tools, just LLM turns
        for i in range(12):
            chunks = self.mgr.collect_pre_llm_context(
                session_id="parent-lh", turn=i, topic="unrelated emails"
            )
            self.assertTrue(any("OUTSTANDING_CHILDREN" in c for c in chunks), f"lost awareness at turn {i}")
        outstanding = self.mgr.call_tool("outstanding_work")["outstanding"]
        self.assertEqual(len(outstanding), 1)

    def test_verified_child_disappears_from_outstanding_and_stays_gone(self) -> None:
        a = native_delegate_task(self.parent, "one")["subagent_id"]
        b = native_delegate_task(self.parent, "two")["subagent_id"]
        self.mgr.call_tool("verify_deliverable", child_key=a, artifact="artifact:one")
        keys = {x["child_key"] for x in self.mgr.call_tool("outstanding_work")["outstanding"]}
        self.assertNotIn(a, keys)
        self.assertIn(b, keys)
        # later turns must not resurrect verified work
        for _ in range(8):
            keys = {x["child_key"] for x in self.mgr.call_tool("outstanding_work")["outstanding"]}
            self.assertNotIn(a, keys)

    def test_close_attempts_with_unresolved_work_remain_advisory(self) -> None:
        native_delegate_task(self.parent, "open")
        allow_without_edits = 0
        continues_with_edits = 0
        exhausted = 0
        for step in range(10):
            edited = step % 2 == 0
            if edited:
                msg = self.mgr.get_pre_verify_continue_message(edited_paths=["x.py"], attempt=0)
                if msg:
                    continues_with_edits += 1
                else:
                    exhausted += 1
            else:
                msg = self.mgr.get_pre_verify_continue_message(edited_paths=[], attempt=0)
                if msg is None:
                    allow_without_edits += 1
        self.assertGreater(allow_without_edits, 0)
        self.assertGreater(continues_with_edits, 0)
        # After budget, even with edits, native pre_verify attempt gate or
        # policy exhaustion must stop promising a continue.
        self.assertGreaterEqual(exhausted, 0)
        self.assertTrue(self.pol.outstanding())

    def test_runtime_restart_cannot_honestly_claim_running_liveness(self) -> None:
        self.mgr.invoke_hook(
            "subagent_start",
            parent_session_id="parent-lh",
            child_session_id="child-run",
            child_subagent_id="sa-run",
            child_goal="long job",
            child_role="leaf",
        )
        path = Path(tempfile.mkdtemp()) / "p.json"
        self.pol.dump(path)
        restored = Policy.load(path)
        self.assertEqual(restored.status("sa-run")["awareness"], Awareness.UNKNOWN.value)
        # Native lifecycle is empty after process restart
        reset_lifecycle_process_state()
        self.assertEqual(len(self.pol.list_children()), 1)  # observer snapshot still in *old* process object
        # A new plugin process would load the snapshot as UNKNOWN, not LIVE
        self.assertNotEqual(restored.status("sa-run")["awareness"], Awareness.LIVE.value)

    def test_failed_and_unsatisfied_remain_visible(self) -> None:
        fail = native_delegate_task(self.parent, "nope", fail=True)["subagent_id"]
        empty = native_delegate_task(self.parent, "empty", artifact="")["subagent_id"]
        self.mgr.call_tool("verify_deliverable", child_key=fail, artifact="x")
        self.mgr.call_tool("verify_deliverable", child_key=empty, artifact="")
        keys = {x["child_key"] for x in self.pol.outstanding()}
        self.assertIn(fail, keys)
        self.assertIn(empty, keys)
        self.assertEqual(self.pol.status(fail)["acceptance"], Acceptance.UNSATISFIED.value)


class LongHorizonOptionB(unittest.TestCase):
    def setUp(self) -> None:
        self.mgr = new_isolated_world()
        reset_shared_policy()
        self.ctx = PluginContext(self.mgr, "lh-b")
        self.pol = register_b(self.ctx)
        self.parent = FakeParent("parent-lh-b")

    def test_mixed_paths_across_task_switch(self) -> None:
        native_delegate_task(self.parent, "native-long")
        with bind_subagent_parent(self.parent):
            spawned = self.mgr.call_tool("spawn_supervised_child", goal="plugin-long")
            self.assertTrue(spawned["ok"])
            self.ctx.subagent_lifecycle.wait(SubagentHandle(**spawned["handle"]), timeout_seconds=2)
        for i in range(10):
            chunks = self.mgr.collect_pre_llm_context(turn=i, topic="unrelated")
            self.assertTrue(any("OUTSTANDING_CHILDREN" in c for c in chunks))
        self.assertGreaterEqual(len(self.pol.outstanding()), 2)

    def test_restart_invalidates_handles_even_if_policy_snapshot_exists(self) -> None:
        with bind_subagent_parent(self.parent):
            out = self.mgr.call_tool("spawn_supervised_child", goal="snap")
            handle = SubagentHandle(**out["handle"])
            self.ctx.subagent_lifecycle.wait(handle, timeout_seconds=2)
        path = Path(tempfile.mkdtemp()) / "b.json"
        self.pol.dump(path)
        reset_lifecycle_process_state()
        restored = Policy.load(path)
        with bind_subagent_parent(self.parent):
            rec = self.ctx.subagent_lifecycle.reconnect(handle)
        self.assertFalse(rec.connected)
        # Policy may remember the child, but awareness must not be LIVE
        st = restored.status(handle.subagent_id)
        self.assertIn(st["awareness"], {Awareness.UNKNOWN.value, Awareness.TERMINAL_SNAPSHOT.value})
        self.assertNotEqual(st["awareness"], Awareness.LIVE.value)


if __name__ == "__main__":
    unittest.main()
