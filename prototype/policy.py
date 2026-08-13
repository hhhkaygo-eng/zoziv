"""Shared supervision policy store.

Acceptance is *not* native terminal state. This module is a PROPOSAL encoded
as executable policy, measured only against the synthetic fixture.

Invariants the prototypes must keep:
  1. terminal_state and acceptance_state are independent fields
  2. hooks and tools must share one instance (or an explicit module singleton)
  3. outstanding = known children whose acceptance is not VERIFIED
  4. after process restart, running-native liveness is UNKNOWN unless the
     native lifecycle still has the record (it will not)
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional


class Acceptance(str, Enum):
    PENDING = "PENDING"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"
    UNSATISFIED = "UNSATISFIED"
    STALE = "STALE"


class Awareness(str, Enum):
    LIVE = "LIVE"
    TERMINAL_SNAPSHOT = "TERMINAL_SNAPSHOT"
    UNKNOWN = "UNKNOWN"


@dataclass
class ChildRecord:
    child_key: str
    parent_session_id: Optional[str]
    child_session_id: Optional[str]
    child_subagent_id: Optional[str]
    goal: Optional[str]
    role: Optional[str]
    native_status: Optional[str]
    summary: Optional[str]
    acceptance: Acceptance = Acceptance.PENDING
    awareness: Awareness = Awareness.LIVE
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    verified_at: Optional[float] = None
    verify_reason: Optional[str] = None
    source_path: str = "hook"  # hook | lifecycle | model_claim
    close_nudges: int = 0

    def to_public(self) -> Dict[str, Any]:
        d = asdict(self)
        d["acceptance"] = self.acceptance.value
        d["awareness"] = self.awareness.value
        return d


class Policy:
    """In-process policy. Not a second child lifecycle authority."""

    def __init__(self, *, close_budget: int = 3) -> None:
        self.lock = threading.RLock()
        self.children: Dict[str, ChildRecord] = {}
        self.close_budget = close_budget
        self.events: List[Dict[str, Any]] = []
        self.restarted = False

    def _note(self, kind: str, **fields: Any) -> None:
        self.events.append({"kind": kind, "t": time.time(), **fields})

    def _key_from_start(self, kwargs: Dict[str, Any]) -> str:
        sid = kwargs.get("child_subagent_id") or kwargs.get("child_session_id")
        if sid:
            return str(sid)
        return f"anon-{len(self.children)+1}-{time.time()}"

    def _key_from_stop(self, kwargs: Dict[str, Any]) -> Optional[str]:
        # Native stop omits child_subagent_id. Join by session id first.
        session_id = kwargs.get("child_session_id")
        if session_id:
            for rec in self.children.values():
                if rec.child_session_id == session_id:
                    return rec.child_key
            return str(session_id)
        # Join gap: no session id and no subagent id → cannot match
        return None

    def on_subagent_start(self, **kwargs: Any) -> None:
        with self.lock:
            key = self._key_from_start(kwargs)
            rec = self.children.get(key)
            if rec is None:
                rec = ChildRecord(
                    child_key=key,
                    parent_session_id=kwargs.get("parent_session_id"),
                    child_session_id=kwargs.get("child_session_id"),
                    child_subagent_id=kwargs.get("child_subagent_id"),
                    goal=kwargs.get("child_goal"),
                    role=kwargs.get("child_role"),
                    native_status="running",
                    summary=None,
                    source_path="hook",
                )
                self.children[key] = rec
            else:
                rec.child_session_id = rec.child_session_id or kwargs.get("child_session_id")
                rec.child_subagent_id = rec.child_subagent_id or kwargs.get("child_subagent_id")
                rec.goal = rec.goal or kwargs.get("child_goal")
                rec.native_status = "running"
                rec.awareness = Awareness.LIVE
                rec.updated_at = time.time()
            self._note("start", key=key)

    def on_subagent_stop(self, **kwargs: Any) -> Optional[str]:
        with self.lock:
            key = self._key_from_stop(kwargs)
            if key is None:
                # Observability failure: terminal event with no join key.
                lost = ChildRecord(
                    child_key=f"lost-{time.time()}",
                    parent_session_id=kwargs.get("parent_session_id"),
                    child_session_id=kwargs.get("child_session_id"),
                    child_subagent_id=None,
                    goal=None,
                    role=kwargs.get("child_role"),
                    native_status=kwargs.get("child_status"),
                    summary=kwargs.get("child_summary"),
                    acceptance=Acceptance.UNSATISFIED,
                    awareness=Awareness.TERMINAL_SNAPSHOT,
                    source_path="hook",
                )
                self.children[lost.child_key] = lost
                self._note("stop_unjoinable", key=lost.child_key)
                return lost.child_key
            rec = self.children.get(key)
            if rec is None:
                rec = ChildRecord(
                    child_key=key,
                    parent_session_id=kwargs.get("parent_session_id"),
                    child_session_id=kwargs.get("child_session_id"),
                    child_subagent_id=None,
                    goal=None,
                    role=kwargs.get("child_role"),
                    native_status=None,
                    summary=None,
                    source_path="hook",
                )
                self.children[key] = rec
            rec.native_status = kwargs.get("child_status")
            rec.summary = kwargs.get("child_summary")
            rec.awareness = Awareness.TERMINAL_SNAPSHOT
            rec.updated_at = time.time()
            # Terminal ≠ accepted. Leave PENDING unless already decided.
            if rec.acceptance == Acceptance.VERIFIED:
                rec.acceptance = Acceptance.STALE
                rec.verify_reason = "native_status_changed_after_verify"
            self._note("stop", key=key, native_status=rec.native_status)
            return key

    def verify_deliverable(
        self,
        child_key: str,
        *,
        artifact: Optional[str],
        predicate: Optional[Any] = None,
        reason: str = "",
    ) -> Dict[str, Any]:
        """Explicit acceptance. Never inferred from native terminal state."""
        with self.lock:
            rec = self.children.get(child_key)
            if rec is None:
                return {"ok": False, "error": "UNKNOWN_CHILD", "child_key": child_key}
            if rec.native_status not in {"completed", "SUCCEEDED", "success"}:
                rec.acceptance = Acceptance.UNSATISFIED
                rec.verify_reason = f"native_status={rec.native_status}"
                rec.updated_at = time.time()
                return {
                    "ok": False,
                    "error": "NOT_TERMINAL_SUCCESS",
                    "acceptance": rec.acceptance.value,
                    "native_status": rec.native_status,
                    "child_key": child_key,
                }
            accepted = True
            if predicate is not None:
                try:
                    accepted = bool(predicate(rec, artifact))
                except Exception as exc:
                    accepted = False
                    reason = f"predicate_error:{type(exc).__name__}"
            elif artifact is None or not str(artifact).strip():
                accepted = False
                reason = reason or "empty_artifact"
            if accepted:
                rec.acceptance = Acceptance.VERIFIED
                rec.verified_at = time.time()
            else:
                rec.acceptance = Acceptance.REJECTED
            rec.verify_reason = reason or ("ok" if accepted else "rejected")
            rec.updated_at = time.time()
            self._note("verify", key=child_key, acceptance=rec.acceptance.value)
            return {
                "ok": accepted,
                "acceptance": rec.acceptance.value,
                "native_status": rec.native_status,
                "child_key": child_key,
                "outstanding": [c.child_key for c in self.outstanding_locked()],
            }

    def model_claim(self, child_key: str, claim: str) -> Dict[str, Any]:
        """Record a model overclaim without changing acceptance."""
        with self.lock:
            rec = self.children.get(child_key)
            self._note("model_claim", key=child_key, claim=claim, known=rec is not None)
            return {
                "recorded": True,
                "accepted": False,
                "reason": "model_claims_are_not_acceptance",
                "known_child": rec is not None,
            }

    def outstanding_locked(self) -> List[ChildRecord]:
        return [
            rec
            for rec in self.children.values()
            if rec.acceptance not in {Acceptance.VERIFIED}
        ]

    def outstanding(self) -> List[Dict[str, Any]]:
        with self.lock:
            return [rec.to_public() for rec in self.outstanding_locked()]

    def status(self, child_key: str) -> Dict[str, Any]:
        with self.lock:
            rec = self.children.get(child_key)
            if rec is None:
                return {"error": "UNKNOWN_CHILD", "awareness": Awareness.UNKNOWN.value}
            return rec.to_public()

    def list_children(self) -> List[Dict[str, Any]]:
        with self.lock:
            return [rec.to_public() for rec in self.children.values()]

    def advisory_close(self, *, files_edited: bool) -> Dict[str, Any]:
        """Honest close: advisory, budget-bounded, never a hard guarantee.

        Returns what a hook *may* emit. The conversation fixture decides
        whether a hook even fires (pre_verify requires file edits).
        """
        with self.lock:
            open_items = self.outstanding_locked()
            if not open_items:
                return {"action": "allow", "outstanding": [], "enforced": False}
            # Count nudges against the policy, not against native children.
            exhausted = all(rec.close_nudges >= self.close_budget for rec in open_items)
            if exhausted:
                self._note("close_budget_exhausted", count=len(open_items))
                return {
                    "action": "allow",
                    "outstanding": [r.child_key for r in open_items],
                    "enforced": False,
                    "advisory_exhausted": True,
                    "message": "CLOSE_BUDGET_EXHAUSTED: unresolved work remains; this is not enforcement.",
                }
            for rec in open_items:
                rec.close_nudges += 1
            # pre_verify only fires when files were edited — report that honestly
            return {
                "action": "continue",
                "message": (
                    "UNRESOLVED_WORK: "
                    + ", ".join(r.child_key for r in open_items)
                    + " still not VERIFIED. This nudge is advisory."
                ),
                "outstanding": [r.child_key for r in open_items],
                "enforced": False,
                "hook_would_fire": files_edited,
            }

    def awareness_context(self) -> str:
        with self.lock:
            items = self.outstanding_locked()
            if not items:
                return ""
            lines = ["OUTSTANDING_CHILDREN (advisory, not enforcement):"]
            for rec in items:
                lines.append(
                    f"- {rec.child_key} native={rec.native_status} "
                    f"acceptance={rec.acceptance.value} awareness={rec.awareness.value}"
                )
            return "\n".join(lines)

    def mark_restart(self) -> None:
        with self.lock:
            self.restarted = True
            for rec in self.children.values():
                if rec.native_status in {None, "running"}:
                    rec.awareness = Awareness.UNKNOWN
                    rec.native_status = "unknown_after_restart"
                else:
                    rec.awareness = Awareness.TERMINAL_SNAPSHOT
                rec.updated_at = time.time()
            self._note("restart")

    def dump(self, path: Path) -> None:
        with self.lock:
            payload = {
                "children": [rec.to_public() for rec in self.children.values()],
                "close_budget": self.close_budget,
            }
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "Policy":
        raw = json.loads(path.read_text(encoding="utf-8"))
        pol = cls(close_budget=int(raw.get("close_budget", 3)))
        for item in raw.get("children", []):
            rec = ChildRecord(
                child_key=item["child_key"],
                parent_session_id=item.get("parent_session_id"),
                child_session_id=item.get("child_session_id"),
                child_subagent_id=item.get("child_subagent_id"),
                goal=item.get("goal"),
                role=item.get("role"),
                native_status=item.get("native_status"),
                summary=item.get("summary"),
                acceptance=Acceptance(item.get("acceptance", "PENDING")),
                awareness=Awareness(item.get("awareness", "UNKNOWN")),
                created_at=item.get("created_at", time.time()),
                updated_at=item.get("updated_at", time.time()),
                verified_at=item.get("verified_at"),
                verify_reason=item.get("verify_reason"),
                source_path=item.get("source_path", "hook"),
                close_nudges=int(item.get("close_nudges", 0)),
            )
            pol.children[rec.child_key] = rec
        pol.mark_restart()
        return pol


_SINGLETON: Optional[Policy] = None
_SINGLETON_LOCK = threading.Lock()


def get_shared_policy() -> Policy:
    global _SINGLETON
    with _SINGLETON_LOCK:
        if _SINGLETON is None:
            _SINGLETON = Policy()
        return _SINGLETON


def reset_shared_policy() -> Policy:
    global _SINGLETON
    with _SINGLETON_LOCK:
        _SINGLETON = Policy()
        return _SINGLETON
