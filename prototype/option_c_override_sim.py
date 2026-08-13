"""Option C — Lifecycle-owning override (simulation only).

This is *not* a recommended plugin. It exists to falsify the idea that
replacing native delegate_task yields a cleaner supervisor.

Failure modes demonstrated:
  - a second launch authority that can diverge from native _active_children
  - model-facing native delegate_task still exists unless we override it
  - override requires operator allow_tool_override (SOURCE FACT) and is
    upgrade-sensitive
"""

from __future__ import annotations

from typing import Any, Dict, List


class OverrideSupervisor:
    def __init__(self) -> None:
        self.owned: Dict[str, Dict[str, Any]] = {}
        self.native_seen: List[str] = []
        self.diverged = False

    def override_delegate_task(self, goal: str) -> Dict[str, Any]:
        key = f"owned-{len(self.owned)+1}"
        self.owned[key] = {"goal": goal, "state": "RUNNING", "authority": "override"}
        return {"child": key, "via": "override"}

    def observe_native_leak(self, native_id: str) -> None:
        """Native delegate_task still fired (override incomplete or raced)."""
        self.native_seen.append(native_id)
        self.diverged = True

    def snapshot(self) -> Dict[str, Any]:
        return {
            "owned": dict(self.owned),
            "native_leaks": list(self.native_seen),
            "duplicate_authority": bool(self.owned) and bool(self.native_seen),
            "diverged": self.diverged,
        }
