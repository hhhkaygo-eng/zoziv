"""Option A — Thin Observer Policy (TOP).

PROPOSAL: a normal plugin that observes native child hooks and exposes
model-facing status/verify tools. It does not launch or cancel children.

Guardrails encoded here:
  - one Policy instance closed over by hooks *and* tools
  - acceptance is explicit and independent of native terminal state
  - close is advisory and budget-bounded
  - pre_verify continue is only claimed when the native gate would fire
  - no lifecycle.launch / no delegate_task override
"""

from __future__ import annotations

from typing import Any, Callable, Optional

from prototype.hermes_fixture import PluginContext
from prototype.policy import Policy, get_shared_policy, reset_shared_policy


def register(ctx: PluginContext, policy: Optional[Policy] = None) -> Policy:
    """Plugin-normal register(ctx). Uses shared policy unless a test injects one."""
    pol = policy if policy is not None else get_shared_policy()

    def on_start(**kwargs: Any) -> None:
        pol.on_subagent_start(**kwargs)

    def on_stop(**kwargs: Any) -> None:
        pol.on_subagent_stop(**kwargs)

    def on_pre_llm(**kwargs: Any) -> dict:
        ctx_txt = pol.awareness_context()
        return {"context": ctx_txt} if ctx_txt else None  # type: ignore[return-value]

    def on_pre_verify(**kwargs: Any) -> Optional[dict]:
        edited = bool(kwargs.get("changed_paths"))
        decision = pol.advisory_close(files_edited=edited)
        if decision.get("action") == "continue" and decision.get("hook_would_fire"):
            return {"action": "continue", "message": decision["message"]}
        return None

    def tool_list_children(**_kwargs: Any) -> dict:
        return {"children": pol.list_children(), "outstanding": pol.outstanding()}

    def tool_child_status(child_key: str, **_kwargs: Any) -> dict:
        return pol.status(child_key)

    def tool_verify_deliverable(child_key: str, artifact: Optional[str] = None, **_kwargs: Any) -> dict:
        def _pred(rec, art):
            # Minimal synthetic predicate: non-empty artifact that is not malformed JSON-ish junk
            if art is None:
                return False
            text = str(art)
            if not text.strip() or text.strip() == "{not-json":
                return False
            if rec.summary and rec.summary.startswith("artifact:"):
                return True
            return "artifact" in text or text.startswith("did:") or rec.summary == art

        return pol.verify_deliverable(child_key, artifact=artifact, predicate=_pred)

    def tool_outstanding(**_kwargs: Any) -> dict:
        return {"outstanding": pol.outstanding(), "enforced": False}

    def tool_model_claim(child_key: str, claim: str = "done", **_kwargs: Any) -> dict:
        return pol.model_claim(child_key, claim)

    ctx.register_hook("subagent_start", on_start)
    ctx.register_hook("subagent_stop", on_stop)
    ctx.register_hook("pre_llm_call", on_pre_llm)
    ctx.register_hook("pre_verify", on_pre_verify)
    ctx.register_tool("list_supervised_children", tool_list_children)
    ctx.register_tool("child_status", tool_child_status)
    ctx.register_tool("verify_deliverable", tool_verify_deliverable)
    ctx.register_tool("outstanding_work", tool_outstanding)
    ctx.register_tool("model_claim_done", tool_model_claim)
    return pol


def register_split_brain(ctx_hooks: PluginContext, ctx_tools: PluginContext) -> tuple[Policy, Policy]:
    """Anti-pattern: hooks and tools close over different Policy instances."""
    hook_pol = Policy()
    tool_pol = Policy()
    register(ctx_hooks, policy=hook_pol)
    # tools-only registration against a different instance
    ctx_tools.register_tool("list_supervised_children", lambda **k: {"children": tool_pol.list_children()})
    ctx_tools.register_tool("verify_deliverable", lambda child_key, artifact=None, **k: tool_pol.verify_deliverable(child_key, artifact=artifact))
    ctx_tools.register_tool("outstanding_work", lambda **k: {"outstanding": tool_pol.outstanding()})
    return hook_pol, tool_pol


__all__ = ["register", "register_split_brain", "reset_shared_policy"]
