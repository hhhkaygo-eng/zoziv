"""Faithful *synthetic* stubs of the pinned Hermes plugin/child surface.

SOURCE FACT citations refer to:
  NousResearch/hermes-agent@01a1037d1e6d7b6eb96a786ef282c3aea4818194

This module is not Hermes and must not be imported as if it were.
It exists so prototypes can be executed and falsified without a live parent.

Epistemic rule used by callers:
  - behavior copied from the cited source is a SOURCE FACT encoded as a fixture
  - outcomes of running this module are MEASUREMENTs of the fixture, not of Hermes
"""

from __future__ import annotations

import dataclasses
import enum
import hashlib
import hmac
import json
import math
import secrets
import threading
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError as FuturesTimeout
from contextlib import contextmanager
from typing import Any, Callable, Dict, List, Mapping, Optional, Set


UPSTREAM_REF = "NousResearch/hermes-agent@01a1037d1e6d7b6eb96a786ef282c3aea4818194"

# SOURCE FACT: hermes_cli/plugins.py:135-218
VALID_HOOKS: Set[str] = {
    "pre_tool_call",
    "post_tool_call",
    "transform_terminal_output",
    "transform_tool_result",
    "transform_llm_output",
    "pre_llm_call",
    "post_llm_call",
    "pre_verify",
    "pre_api_request",
    "post_api_request",
    "api_request_error",
    "on_session_start",
    "on_session_end",
    "on_session_finalize",
    "on_session_reset",
    "on_skill_lifecycle",
    "subagent_start",
    "subagent_stop",
    "pre_gateway_dispatch",
    "pre_approval_request",
    "post_approval_response",
    "kanban_task_claimed",
    "kanban_task_completed",
    "kanban_task_blocked",
}

# SOURCE FACT: agent/verify_hooks.py:21
DEFAULT_MAX_VERIFY_NUDGES = 3

# SOURCE FACT: agent/subagent_lifecycle.py:26,31
PUBLIC_CONTRACT_VERSION = 1
_TERMINAL_RETENTION_SECONDS = 3600


class SubagentLifecycleError(ValueError):
    pass


class SubagentState(str, enum.Enum):
    PENDING = "PENDING"
    STARTING = "STARTING"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    INTERRUPTED = "INTERRUPTED"
    CANCEL_REQUESTED = "CANCEL_REQUESTED"
    CANCELLED = "CANCELLED"
    UNKNOWN = "UNKNOWN"


@dataclasses.dataclass(frozen=True)
class SubagentLaunchRequest:
    goal: str
    context: Optional[str] = None
    role: str = "leaf"
    model: Optional[str] = None
    allowed_toolsets: Optional[tuple[str, ...]] = None
    blocked_tools: tuple[str, ...] = ()
    working_directory: Optional[str] = None
    parent_session_id: Optional[str] = None
    correlation_id: Optional[str] = None
    metadata: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    timeout_seconds: Optional[float] = None


@dataclasses.dataclass(frozen=True)
class SubagentHandle:
    contract_version: int
    subagent_id: str
    parent_session_id: Optional[str]
    correlation_id: Optional[str]
    created_at: float
    provider: Optional[str]
    model: Optional[str]
    role: str
    depth: int
    capability: str

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass(frozen=True)
class SubagentStatus:
    handle: SubagentHandle
    state: SubagentState
    updated_at: float
    diagnostic: Optional[str] = None


@dataclasses.dataclass(frozen=True)
class SubagentTerminalState:
    handle: SubagentHandle
    state: SubagentState
    completed: bool
    timed_out: bool = False
    diagnostic: Optional[str] = None


@dataclasses.dataclass(frozen=True)
class SubagentCancelResult:
    accepted: bool
    already_terminal: bool = False
    unknown_handle: bool = False
    unsupported: bool = False
    state: SubagentState = SubagentState.UNKNOWN


@dataclasses.dataclass(frozen=True)
class SubagentResult:
    handle: SubagentHandle
    terminal_state: SubagentState
    ready: bool
    summary: Optional[str] = None
    error_classification: Optional[str] = None
    error_message: Optional[str] = None
    result_hash: Optional[str] = None


@dataclasses.dataclass(frozen=True)
class SubagentReconnectResult:
    connected: bool
    state: SubagentState
    diagnostic: Optional[str] = None


@dataclasses.dataclass
class _Record:
    handle: SubagentHandle
    state: SubagentState
    updated_at: float
    agent: Any = None
    future: Optional[Future] = None
    result: Optional[SubagentResult] = None
    completed_at: Optional[float] = None


class _Registry:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.records: dict[str, _Record] = {}
        self.correlations: dict[tuple[Optional[str], str], str] = {}


_REGISTRY = _Registry()
_SECRET = secrets.token_bytes(32)
_EXECUTOR = ThreadPoolExecutor(max_workers=8, thread_name_prefix="fixture-lifecycle")
_ACTIVE_PARENT: Any = None
_PARENT_LOCK = threading.Lock()


def reset_lifecycle_process_state() -> None:
    """Simulate process restart: wipe registry and rotate HMAC secret."""
    global _SECRET
    with _REGISTRY.lock:
        _REGISTRY.records.clear()
        _REGISTRY.correlations.clear()
    _SECRET = secrets.token_bytes(32)


@contextmanager
def bind_subagent_parent(parent_agent: Any):
    """SOURCE FACT: agent/subagent_lifecycle.py:172-179; run_agent.py:7848."""
    global _ACTIVE_PARENT
    with _PARENT_LOCK:
        previous = _ACTIVE_PARENT
        _ACTIVE_PARENT = parent_agent
    try:
        yield
    finally:
        with _PARENT_LOCK:
            _ACTIVE_PARENT = previous


def get_active_subagent_parent() -> Any:
    return _ACTIVE_PARENT


class FakeChild:
    def __init__(self, ident: str, session_id: Optional[str], role: str = "leaf") -> None:
        self._subagent_id = ident
        self.session_id = session_id
        self._delegate_role = role
        self._delegate_depth = 1
        self.provider = "fixture"
        self.model = "fixture-model"
        self.interrupted = False

    def hard_interrupt(self, _reason: str) -> None:
        self.interrupted = True


class FakeParent:
    def __init__(self, session_id: str, enabled_toolsets: Optional[List[str]] = None) -> None:
        self.session_id = session_id
        self.enabled_toolsets = enabled_toolsets or ["file", "terminal"]
        self._current_turn_id = "turn-1"
        self._active_children: List[Any] = []
        self._turn_file_mutation_paths: Set[str] = set()
        self._pre_verify_nudges = 0
        self.platform = "cli"
        self.model = "fixture-model"


class SubagentLifecycleService:
    """SOURCE FACT encoding of agent/subagent_lifecycle.py:187-540."""

    def __init__(self, parent_agent_resolver: Callable[[], Any]) -> None:
        self._parent_agent_resolver = parent_agent_resolver

    def launch(self, request: SubagentLaunchRequest) -> SubagentHandle:
        parent = self._parent_agent_resolver()
        if parent is None:
            raise SubagentLifecycleError("No active Hermes parent session is available.")
        self._validate_request(request, parent)
        parent_session_id = str(getattr(parent, "session_id", "") or "") or None
        if request.parent_session_id and request.parent_session_id != parent_session_id:
            raise SubagentLifecycleError("parent_session_id does not match the active session.")
        correlation_key = (parent_session_id, request.correlation_id or "")
        with _REGISTRY.lock:
            if request.correlation_id and correlation_key in _REGISTRY.correlations:
                raise SubagentLifecycleError("Duplicate correlation_id for this parent session.")

        child = _build_child_agent(parent, request)
        subagent_id = child._subagent_id
        created = time.time()
        handle = SubagentHandle(
            PUBLIC_CONTRACT_VERSION,
            subagent_id,
            parent_session_id,
            request.correlation_id,
            created,
            child.provider,
            child.model,
            child._delegate_role,
            child._delegate_depth,
            self._capability(subagent_id, parent_session_id, created),
        )
        record = _Record(handle, SubagentState.PENDING, created, agent=child)
        with _REGISTRY.lock:
            _REGISTRY.records[subagent_id] = record
            if request.correlation_id:
                _REGISTRY.correlations[correlation_key] = subagent_id
        record.future = _EXECUTOR.submit(self._run, record, request.goal, parent)
        return handle

    def status(self, handle: SubagentHandle) -> SubagentStatus:
        record = self._record(handle)
        if record is None:
            return SubagentStatus(handle, SubagentState.UNKNOWN, time.time(), "UNKNOWN_HANDLE")
        with _REGISTRY.lock:
            return SubagentStatus(record.handle, record.state, record.updated_at)

    def wait(self, handle: SubagentHandle, *, timeout_seconds: Optional[float] = None) -> SubagentTerminalState:
        record = self._record(handle)
        if record is None:
            return SubagentTerminalState(handle, SubagentState.UNKNOWN, True, diagnostic="UNKNOWN_HANDLE")
        future = record.future
        if future is not None:
            try:
                future.result(timeout=timeout_seconds)
            except FuturesTimeout:
                return SubagentTerminalState(record.handle, record.state, False, True)
            except Exception:
                pass
        with _REGISTRY.lock:
            return SubagentTerminalState(record.handle, record.state, record.result is not None)

    def cancel(self, handle: SubagentHandle, *, reason: str) -> SubagentCancelResult:
        record = self._record(handle)
        if record is None:
            return SubagentCancelResult(False, unknown_handle=True)
        with _REGISTRY.lock:
            if record.result is not None:
                return SubagentCancelResult(False, already_terminal=True, state=record.state)
            agent = record.agent
            record.state = SubagentState.CANCEL_REQUESTED
            record.updated_at = time.time()
        if agent is None:
            return SubagentCancelResult(False, unsupported=True, state=SubagentState.CANCEL_REQUESTED)
        agent.hard_interrupt(reason)
        return SubagentCancelResult(True, state=SubagentState.CANCEL_REQUESTED)

    def result(self, handle: SubagentHandle) -> SubagentResult:
        record = self._record(handle)
        if record is None:
            return SubagentResult(handle, SubagentState.UNKNOWN, False, error_classification="UNKNOWN_HANDLE")
        with _REGISTRY.lock:
            if record.result is not None:
                return record.result
            return SubagentResult(record.handle, record.state, False, error_classification="NOT_READY")

    def reconnect(self, handle: SubagentHandle) -> SubagentReconnectResult:
        record = self._record(handle)
        if record is None:
            return SubagentReconnectResult(False, SubagentState.UNKNOWN, "RECONNECT_UNAVAILABLE")
        with _REGISTRY.lock:
            return SubagentReconnectResult(True, record.state)

    def _record(self, handle: SubagentHandle) -> Optional[_Record]:
        if not isinstance(handle, SubagentHandle) or handle.contract_version != PUBLIC_CONTRACT_VERSION:
            return None
        if not isinstance(handle.subagent_id, str) or not handle.subagent_id:
            return None
        if isinstance(handle.created_at, bool) or not isinstance(handle.created_at, (int, float)):
            return None
        if not math.isfinite(handle.created_at):
            return None
        if not hmac.compare_digest(
            handle.capability,
            self._capability(handle.subagent_id, handle.parent_session_id, handle.created_at),
        ):
            return None
        parent = self._parent_agent_resolver()
        active_parent_id = str(getattr(parent, "session_id", "") or "") or None
        if active_parent_id != handle.parent_session_id:
            return None
        with _REGISTRY.lock:
            return _REGISTRY.records.get(handle.subagent_id)

    def _run(self, record: _Record, goal: str, parent: Any) -> None:
        with _REGISTRY.lock:
            if record.state is not SubagentState.CANCEL_REQUESTED:
                record.state = SubagentState.RUNNING
            record.updated_at = time.time()
        raw = _run_child_lifecycle(goal, record.agent, parent)
        status = str(raw.get("status", "error"))
        if status == "completed":
            state = SubagentState.SUCCEEDED
        elif status == "interrupted":
            state = (
                SubagentState.CANCELLED
                if record.state == SubagentState.CANCEL_REQUESTED
                else SubagentState.INTERRUPTED
            )
        else:
            state = SubagentState.FAILED
        result = SubagentResult(
            record.handle,
            state,
            True,
            summary=raw.get("summary"),
            error_classification=None if state == SubagentState.SUCCEEDED else status.upper(),
            error_message=raw.get("error"),
        )
        payload = dataclasses.asdict(result)
        payload.pop("result_hash", None)
        result = dataclasses.replace(
            result,
            result_hash=hashlib.sha256(
                json.dumps(payload, sort_keys=True, default=str).encode()
            ).hexdigest(),
        )
        with _REGISTRY.lock:
            record.agent = None
            record.result = result
            record.state = result.terminal_state
            record.completed_at = time.time()
            record.updated_at = record.completed_at

    @staticmethod
    def _capability(subagent_id: str, parent_session_id: Optional[str], created_at: float) -> str:
        value = f"{subagent_id}|{parent_session_id or ''}|{created_at:.6f}".encode()
        return hmac.new(_SECRET, value, hashlib.sha256).hexdigest()

    @staticmethod
    def _validate_request(request: SubagentLaunchRequest, parent: Any) -> None:
        if not isinstance(request, SubagentLaunchRequest) or not request.goal.strip():
            raise SubagentLifecycleError("goal must be a non-empty string.")
        if request.role not in {"leaf", "orchestrator"}:
            raise SubagentLifecycleError("role must be 'leaf' or 'orchestrator'.")
        if request.timeout_seconds is not None:
            raise SubagentLifecycleError("Per-launch timeout is not supported.")
        if request.working_directory is not None:
            raise SubagentLifecycleError("working_directory is not supported.")
        if request.blocked_tools:
            raise SubagentLifecycleError("Per-tool blocking is not supported.")


class PluginManager:
    """SOURCE FACT: hermes_cli/plugins.py PluginManager hook/tool bus."""

    def __init__(self) -> None:
        self._hooks: Dict[str, List[Callable]] = {}
        self._tools: Dict[str, Callable] = {}
        self._unknown_hooks_stored: List[str] = []

    def register_hook(self, hook_name: str, callback: Callable) -> None:
        # SOURCE FACT: unknown hook names are stored (plugins.py:1186-1194)
        if hook_name not in VALID_HOOKS:
            self._unknown_hooks_stored.append(hook_name)
        self._hooks.setdefault(hook_name, []).append(callback)

    def register_tool(self, name: str, handler: Callable) -> None:
        self._tools[name] = handler

    def has_hook(self, hook_name: str) -> bool:
        return bool(self._hooks.get(hook_name))

    def invoke_hook(self, hook_name: str, **kwargs: Any) -> List[Any]:
        # SOURCE FACT: each callback isolated (plugins.py:1914-1949)
        results: List[Any] = []
        for cb in self._hooks.get(hook_name, []):
            try:
                ret = cb(**kwargs)
                if ret is not None:
                    results.append(ret)
            except Exception:
                continue
        return results

    def call_tool(self, name: str, **kwargs: Any) -> Any:
        if name not in self._tools:
            raise KeyError(name)
        return self._tools[name](**kwargs)

    def resolve_pre_tool_block(self, tool_name: str, args: Optional[dict] = None) -> Optional[str]:
        # SOURCE FACT: first valid block/approve wins (plugins.py:2181-2197)
        for result in self.invoke_hook("pre_tool_call", tool_name=tool_name, args=args or {}):
            if not isinstance(result, dict):
                continue
            if result.get("action") == "block" and isinstance(result.get("message"), str) and result["message"]:
                return result["message"]
        return None

    def get_pre_verify_continue_message(
        self,
        *,
        edited_paths: List[str],
        attempt: int,
        max_nudges: int = DEFAULT_MAX_VERIFY_NUDGES,
        final_response: str = "",
    ) -> Optional[str]:
        # SOURCE FACT: conversation_loop.py:7109 — requires edits + budget
        if not edited_paths or attempt >= max_nudges or not self.has_hook("pre_verify"):
            return None
        for result in self.invoke_hook(
            "pre_verify",
            coding=True,
            attempt=attempt,
            final_response=final_response,
            changed_paths=list(edited_paths),
        ):
            if not isinstance(result, dict):
                continue
            action = str(result.get("action") or result.get("decision") or "").strip().lower()
            if action not in ("continue", "block"):
                continue
            message = result.get("message") or result.get("reason")
            if isinstance(message, str) and message.strip():
                return message.strip()
        return None

    def collect_pre_llm_context(self, **kwargs: Any) -> List[str]:
        chunks: List[str] = []
        for result in self.invoke_hook("pre_llm_call", **kwargs):
            if isinstance(result, str) and result.strip():
                chunks.append(result.strip())
            elif isinstance(result, dict) and result.get("context"):
                chunks.append(str(result["context"]))
        return chunks


class PluginContext:
    def __init__(self, manager: PluginManager, name: str = "fixture-plugin") -> None:
        self.manager = manager
        self.name = name
        self._subagent_lifecycle: Optional[SubagentLifecycleService] = None

    def register_hook(self, hook_name: str, callback: Callable) -> None:
        self.manager.register_hook(hook_name, callback)

    def register_tool(self, name: str, handler: Callable, **_kwargs: Any) -> None:
        self.manager.register_tool(name, handler)

    @property
    def subagent_lifecycle(self) -> SubagentLifecycleService:
        # SOURCE FACT: new service per PluginContext, shared process registry
        if self._subagent_lifecycle is None:
            self._subagent_lifecycle = SubagentLifecycleService(get_active_subagent_parent)
        return self._subagent_lifecycle


def _build_child_agent(parent: FakeParent, request: SubagentLaunchRequest) -> FakeChild:
    ident = f"sa-{uuid.uuid4().hex[:10]}"
    # Native builder assigns a session id; tests can later force None to
    # reproduce the stop-hook join gap.
    child = FakeChild(ident, session_id=f"child-{ident}", role=request.role)
    parent._active_children.append(child)
    return child


def _run_child_lifecycle(goal: str, child: FakeChild, parent: FakeParent) -> Dict[str, Any]:
    """Native-like run + finalize.

    SOURCE FACT: subagent_stop lacks child_subagent_id
    (tools/delegate_tool.py:2718-2729).
    """
    started = time.time()
    get_plugin_manager().invoke_hook(
        "subagent_start",
        parent_session_id=parent.session_id,
        parent_turn_id=parent._current_turn_id,
        child_session_id=child.session_id,
        child_subagent_id=child._subagent_id,
        child_role=child._delegate_role,
        child_goal=goal,
    )
    status = "completed"
    summary = f"did:{goal}"
    error = None
    # Cooperative cancel window — short so tests stay fast.
    for _ in range(15):
        if child.interrupted:
            status = "interrupted"
            summary = None
            error = "interrupted"
            break
        time.sleep(0.002)
    duration = time.time() - started
    # Finalize like _run_child_lifecycle → _finalize_child_results
    get_plugin_manager().invoke_hook(
        "subagent_stop",
        parent_session_id=parent.session_id,
        parent_turn_id=parent._current_turn_id,
        child_session_id=child.session_id,
        # INTENTIONAL OMISSION: child_subagent_id is not in the native stop payload
        child_role=child._delegate_role,
        child_summary=summary,
        child_status=status,
        tool_call_history=[],
        duration_ms=int(duration * 1000),
    )
    try:
        parent._active_children.remove(child)
    except ValueError:
        pass
    return {
        "status": status,
        "summary": summary,
        "error": error,
        "duration_seconds": duration,
    }


# Native delegate_task path (model-facing), independent of lifecycle.launch
def native_delegate_task(
    parent: FakeParent,
    goal: str,
    *,
    session_id: Optional[str] = "__auto__",
    fail: bool = False,
    hang: bool = False,
    artifact: Optional[str] = None,
    malformed: bool = False,
) -> Dict[str, Any]:
    """Simulate the model calling native delegate_task (not the plugin lifecycle API)."""
    ident = f"sa-{uuid.uuid4().hex[:10]}"
    if session_id == "__auto__":
        session_id = f"child-{ident}"
    child = FakeChild(ident, session_id=session_id)
    parent._active_children.append(child)
    mgr = get_plugin_manager()
    mgr.invoke_hook(
        "subagent_start",
        parent_session_id=parent.session_id,
        parent_turn_id=parent._current_turn_id,
        child_session_id=child.session_id,
        child_subagent_id=child._subagent_id,
        child_role="leaf",
        child_goal=goal,
    )
    if hang:
        return {"status": "running", "child": child, "subagent_id": ident}
    if fail:
        status, summary = "error", None
    elif malformed:
        status, summary = "completed", "{not-json"
    else:
        status = "completed"
        summary = artifact if artifact is not None else f"artifact:{goal}"
    mgr.invoke_hook(
        "subagent_stop",
        parent_session_id=parent.session_id,
        parent_turn_id=parent._current_turn_id,
        child_session_id=child.session_id,
        child_role="leaf",
        child_summary=summary,
        child_status=status,
        tool_call_history=[],
        duration_ms=5,
    )
    try:
        parent._active_children.remove(child)
    except ValueError:
        pass
    return {
        "status": status,
        "summary": summary,
        "subagent_id": ident,
        "child_session_id": child.session_id,
    }


_MANAGER: Optional[PluginManager] = None


def get_plugin_manager() -> PluginManager:
    global _MANAGER
    if _MANAGER is None:
        _MANAGER = PluginManager()
    return _MANAGER


def reset_plugin_manager() -> None:
    """New process-local plugin manager (also models force-rediscovery clearing hooks)."""
    global _MANAGER
    _MANAGER = PluginManager()


def new_isolated_world() -> PluginManager:
    """Reset both plugin bus and lifecycle registry."""
    reset_plugin_manager()
    reset_lifecycle_process_state()
    return get_plugin_manager()
