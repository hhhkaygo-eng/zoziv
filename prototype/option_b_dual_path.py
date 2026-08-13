"""Option B — Dual-Path Supervisor (DPS).

PROPOSAL: observe native hooks *and* wrap the public lifecycle launch API
behind a model-facing spawn tool. Still does not override native
delegate_task, so two spawn paths exist.

This is the stronger-control competitor. Evals exist to show where the extra
authority is real and where it is an illusion.
"""

from __future__ import annotations

from typing import Any, Optional

from prototype.hermes_fixture import (
    PluginContext,
    SubagentLaunchRequest,
    SubagentLifecycleError,
    get_active_subagent_parent,
)
from prototype.option_a_thin_observer import register as register_observer
from prototype.policy import Policy


def register(ctx: PluginContext, policy: Optional[Policy] = None) -> Policy:
    pol = register_observer(ctx, policy=policy)

    def tool_spawn(goal: str, correlation_id: Optional[str] = None, **_kwargs: Any) -> dict:
        parent = get_active_subagent_parent()
        if parent is None:
            return {
                "ok": False,
                "error": "NO_ACTIVE_PARENT",
                "note": "Native launch requires bind_subagent_parent during a parent turn.",
            }
        try:
            handle = ctx.subagent_lifecycle.launch(
                SubagentLaunchRequest(goal=goal, correlation_id=correlation_id)
            )
        except SubagentLifecycleError as exc:
            return {"ok": False, "error": type(exc).__name__, "message": str(exc)}
        # Mirror into policy under the native subagent id (also received via hook).
        pol.on_subagent_start(
            parent_session_id=handle.parent_session_id,
            child_subagent_id=handle.subagent_id,
            child_session_id=None,
            child_role=handle.role,
            child_goal=goal,
        )
        rec = pol.children.get(handle.subagent_id)
        if rec is not None:
            rec.source_path = "lifecycle"
        return {
            "ok": True,
            "handle": handle.to_dict(),
            "note": "Handle is process-local; reconnect after restart is unavailable.",
        }

    def tool_lifecycle_status(handle_dict: dict, **_kwargs: Any) -> dict:
        from prototype.hermes_fixture import SubagentHandle

        try:
            handle = SubagentHandle(**handle_dict)
        except Exception as exc:
            return {"ok": False, "error": "MALFORMED_HANDLE", "message": str(exc)}
        st = ctx.subagent_lifecycle.status(handle)
        return {
            "ok": True,
            "native_state": st.state.value,
            "diagnostic": st.diagnostic,
            "policy": pol.status(handle.subagent_id),
        }

    def tool_cancel(handle_dict: dict, reason: str = "supervisor", **_kwargs: Any) -> dict:
        from prototype.hermes_fixture import SubagentHandle

        try:
            handle = SubagentHandle(**handle_dict)
        except Exception as exc:
            return {"ok": False, "error": "MALFORMED_HANDLE", "message": str(exc)}
        result = ctx.subagent_lifecycle.cancel(handle, reason=reason)
        return {
            "accepted": result.accepted,
            "unknown_handle": result.unknown_handle,
            "already_terminal": result.already_terminal,
            "state": result.state.value,
            "note": "Cancel is cooperative and only works for lifecycle-launched children.",
        }

    ctx.register_tool("spawn_supervised_child", tool_spawn)
    ctx.register_tool("lifecycle_status", tool_lifecycle_status)
    ctx.register_tool("cancel_supervised_child", tool_cancel)
    return pol


__all__ = ["register"]
