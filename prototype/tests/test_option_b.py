"""Option B measurements: extra authority vs extra failure surface."""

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
    SubagentHandle,
    bind_subagent_parent,
    native_delegate_task,
    new_isolated_world,
    reset_lifecycle_process_state,
)
from prototype.option_b_dual_path import register
from prototype.policy import Acceptance, reset_shared_policy


class OptionBTests(unittest.TestCase):
    def setUp(self) -> None:
        self.mgr = new_isolated_world()
        reset_shared_policy()
        self.ctx = PluginContext(self.mgr, "dual-path")
        self.pol = register(self.ctx)
        self.parent = FakeParent("parent-b")

    def test_spawn_requires_active_parent(self) -> None:
        out = self.mgr.call_tool("spawn_supervised_child", goal="x")
        self.assertFalse(out["ok"])
        self.assertEqual(out["error"], "NO_ACTIVE_PARENT")

    def test_spawn_and_wait_via_lifecycle(self) -> None:
        with bind_subagent_parent(self.parent):
            out = self.mgr.call_tool("spawn_supervised_child", goal="lifecycle child")
            self.assertTrue(out["ok"])
            handle = SubagentHandle(**out["handle"])
            terminal = self.ctx.subagent_lifecycle.wait(handle, timeout_seconds=2)
            self.assertTrue(terminal.completed)
            self.assertEqual(terminal.state.value, "SUCCEEDED")
        st = self.mgr.call_tool("child_status", child_key=handle.subagent_id)
        # Hook stop should have landed; acceptance still pending
        self.assertEqual(st["acceptance"], Acceptance.PENDING.value)

    def test_cancel_lifecycle_child(self) -> None:
        with bind_subagent_parent(self.parent):
            out = self.mgr.call_tool("spawn_supervised_child", goal="cancel me")
            handle = out["handle"]
            cancelled = self.mgr.call_tool("cancel_supervised_child", handle_dict=handle)
            self.assertTrue(cancelled["accepted"])
            self.ctx.subagent_lifecycle.wait(SubagentHandle(**handle), timeout_seconds=2)

    def test_cannot_cancel_hook_only_native_child(self) -> None:
        native = native_delegate_task(self.parent, "native only", hang=True)
        fake_handle = {
            "contract_version": 1,
            "subagent_id": native["subagent_id"],
            "parent_session_id": "parent-b",
            "correlation_id": None,
            "created_at": 1.0,
            "provider": "fixture",
            "model": "fixture-model",
            "role": "leaf",
            "depth": 1,
            "capability": "forged",
        }
        with bind_subagent_parent(self.parent):
            result = self.mgr.call_tool("cancel_supervised_child", handle_dict=fake_handle)
        self.assertFalse(result["accepted"])
        self.assertTrue(result["unknown_handle"])

    def test_native_and_lifecycle_paths_both_observed(self) -> None:
        native_delegate_task(self.parent, "via native")
        with bind_subagent_parent(self.parent):
            spawned = self.mgr.call_tool("spawn_supervised_child", goal="via lifecycle")
            self.assertTrue(spawned["ok"])
            self.ctx.subagent_lifecycle.wait(SubagentHandle(**spawned["handle"]), timeout_seconds=2)
        kids = self.mgr.call_tool("list_supervised_children")["children"]
        self.assertGreaterEqual(len(kids), 2)

    def test_duplicate_correlation_rejected(self) -> None:
        with bind_subagent_parent(self.parent):
            a = self.mgr.call_tool("spawn_supervised_child", goal="one", correlation_id="c1")
            b = self.mgr.call_tool("spawn_supervised_child", goal="two", correlation_id="c1")
            self.assertTrue(a["ok"])
            self.assertFalse(b["ok"])
            self.ctx.subagent_lifecycle.wait(SubagentHandle(**a["handle"]), timeout_seconds=2)

    def test_reconnect_after_restart_unavailable(self) -> None:
        with bind_subagent_parent(self.parent):
            out = self.mgr.call_tool("spawn_supervised_child", goal="ephemeral")
            handle = SubagentHandle(**out["handle"])
            self.ctx.subagent_lifecycle.wait(handle, timeout_seconds=2)
        reset_lifecycle_process_state()
        with bind_subagent_parent(self.parent):
            rec = self.ctx.subagent_lifecycle.reconnect(handle)
        self.assertFalse(rec.connected)
        self.assertEqual(rec.diagnostic, "RECONNECT_UNAVAILABLE")

    def test_other_parent_cannot_see_handle(self) -> None:
        with bind_subagent_parent(self.parent):
            out = self.mgr.call_tool("spawn_supervised_child", goal="secret")
            handle = SubagentHandle(**out["handle"])
            self.ctx.subagent_lifecycle.wait(handle, timeout_seconds=2)
        other = FakeParent("other-parent")
        with bind_subagent_parent(other):
            st = self.ctx.subagent_lifecycle.status(handle)
        self.assertEqual(st.state.value, "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
