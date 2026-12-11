"""Cooperative single yield for periodic reconciliation.

Personal native amendments register a per-setup request before they acquire the
setup lock. A background periodic tick may release that lock once, at a safe
boundary, so the oldest pending amendment can run. The tick then re-acquires,
discards pre-yield REST snapshots, and continues. Priority WebSocket fills do
not use this path and keep a blocking acquire.

Clock: waits are ``time.monotonic`` deltas reported in milliseconds. They are
not client ``performance.now`` values and they are not written into the
seconds-based timing ``marks`` dict.
"""

from __future__ import annotations

import contextvars
import os
import threading
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator

_DEFAULT_YIELD_WAIT_S = 30.0
_REACQUIRE_HOOK: Callable[[], bool] | None = None


class AmendRequestBlocked(Exception):
    """The personal amend did not acquire the setup lock."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class CooperativeYieldAbort(Exception):
    """The periodic tick must not continue on pre-yield state."""

    def __init__(self, reason: str, meta: dict[str, Any] | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.meta = dict(meta or {})


@dataclass
class LockHold:
    """Tracks whether the periodic thread currently owns the setup lock."""

    held: bool = False


@dataclass
class AmendRequest:
    request_id: int
    kind: str
    done: threading.Event = field(default_factory=threading.Event)
    cancelled: bool = False
    blocked_reason: str = "amend_request_cancelled"
    acquired: bool = False


@dataclass
class _SetupYieldState:
    cv: threading.Condition
    pending: dict[int, AmendRequest] = field(default_factory=dict)
    order: deque[int] = field(default_factory=deque)
    next_id: int = 1
    yield_active: bool = False
    yield_target: int | None = None


@dataclass
class PeriodicYieldContext:
    symbol: str
    live_setup_id: str
    hold: LockHold
    lock: threading.RLock
    exec_root: Any = None
    yielded: bool = False
    write_inflight: int = 0
    protected_section: str = ""
    suppressed_boundaries: list[str] = field(default_factory=list)
    last_meta: dict[str, Any] = field(default_factory=dict)


_GUARD = threading.Lock()
_STATES: dict[str, _SetupYieldState] = {}
_CTX: contextvars.ContextVar[PeriodicYieldContext | None] = contextvars.ContextVar(
    "hlm_periodic_yield",
    default=None,
)


def cooperative_yield_enabled() -> bool:
    """Default on. Mock harness may set HLM_COOPERATIVE_YIELD_ENABLED=0; production has no yield module."""
    import os

    return os.environ.get("HLM_COOPERATIVE_YIELD_ENABLED", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def yield_wait_timeout_s() -> float:
    """Bound on how long one periodic yield waits for the selected amend."""
    raw = os.environ.get("HLM_AMEND_YIELD_WAIT_S", "").strip()
    if not raw:
        return _DEFAULT_YIELD_WAIT_S
    try:
        return max(0.0, float(raw))
    except ValueError:
        return _DEFAULT_YIELD_WAIT_S


def set_reacquire_hook_for_tests(hook: Callable[[], bool] | None) -> None:
    global _REACQUIRE_HOOK
    _REACQUIRE_HOOK = hook


def _key(symbol: str, live_setup_id: str) -> str:
    return f"{symbol.upper()}:{live_setup_id}"


def _state(symbol: str, live_setup_id: str) -> _SetupYieldState:
    k = _key(symbol, live_setup_id)
    with _GUARD:
        st = _STATES.get(k)
        if st is None:
            st = _SetupYieldState(cv=threading.Condition())
            _STATES[k] = st
        return st


def _peek(symbol: str, live_setup_id: str) -> _SetupYieldState | None:
    with _GUARD:
        return _STATES.get(_key(symbol, live_setup_id))


@contextmanager
def personal_amend_lock(symbol: str, live_setup_id: str, *, kind: str) -> Iterator[AmendRequest]:
    """Register, then take the setup lock, then clear the request after release.

    On cancellation the body still runs and sees ``acquired`` false. Callers
    return before any exchange write in that case.
    """
    req = register_personal_amend(symbol, live_setup_id, kind=kind)
    try:
        try:
            from .hlm_live_worker_queue_v1 import serialized_setup

            with serialized_setup(symbol, live_setup_id, amend_request_id=req.request_id):
                req.acquired = True
                yield req
        except AmendRequestBlocked as exc:
            req.acquired = False
            req.blocked_reason = exc.reason
            yield req
    finally:
        close_personal_amend(symbol, live_setup_id, req.request_id)


def register_personal_amend(symbol: str, live_setup_id: str, *, kind: str) -> AmendRequest:
    st = _state(symbol, live_setup_id)
    with st.cv:
        req = AmendRequest(request_id=st.next_id, kind=str(kind or "native_amend"))
        st.next_id += 1
        st.pending[req.request_id] = req
        st.order.append(req.request_id)
        st.cv.notify_all()
        return req


def close_personal_amend(symbol: str, live_setup_id: str, request_id: int) -> None:
    """Drop one request. A completed id cannot remove a newer pending request."""
    st = _peek(symbol, live_setup_id)
    if st is None:
        return
    with st.cv:
        req = st.pending.pop(int(request_id), None)
        if req is not None:
            req.done.set()
        try:
            st.order.remove(int(request_id))
        except ValueError:
            pass
        st.cv.notify_all()


def amend_blocked_reason(symbol: str, live_setup_id: str, request_id: int) -> str:
    st = _peek(symbol, live_setup_id)
    if st is None:
        return "amend_request_cancelled"
    with st.cv:
        req = st.pending.get(int(request_id))
        if req is None:
            return "amend_request_cancelled"
        return req.blocked_reason or "amend_request_cancelled"


def cancel_personal_amend(symbol: str, live_setup_id: str, request_id: int) -> None:
    st = _peek(symbol, live_setup_id)
    if st is None:
        return
    with st.cv:
        req = st.pending.get(int(request_id))
        if req is None:
            return
        req.cancelled = True
        req.blocked_reason = "amend_request_cancelled"
        st.cv.notify_all()


def personal_amend_pending(symbol: str, live_setup_id: str) -> bool:
    st = _peek(symbol, live_setup_id)
    if st is None:
        return False
    with st.cv:
        return any(not st.pending[i].cancelled for i in st.order if i in st.pending)


def pending_personal_amend_ids(symbol: str, live_setup_id: str) -> list[int]:
    st = _peek(symbol, live_setup_id)
    if st is None:
        return []
    with st.cv:
        return [i for i in st.order if i in st.pending and not st.pending[i].cancelled]


def notify_setup_waiters(symbol: str, live_setup_id: str) -> None:
    st = _peek(symbol, live_setup_id)
    if st is None:
        return
    with st.cv:
        st.cv.notify_all()


def acquire_personal_amend_lock(
    lock: threading.RLock,
    symbol: str,
    live_setup_id: str,
    request_id: int,
) -> bool:
    """Non-blocking lock attempts under the setup condition.

    Waiters are not queued on the RLock, so a periodic yield can hand the lock
    to one selected request. Other personal amends stay on this condition until
    that handoff ends. Priority WebSocket fills do not call this function.
    """
    st = _state(symbol, live_setup_id)
    with st.cv:
        while True:
            req = st.pending.get(int(request_id))
            if req is None or req.cancelled:
                return False
            if st.yield_active and st.yield_target != int(request_id):
                st.cv.wait()
                continue
            if lock.acquire(blocking=False):
                return True
            st.cv.wait()


def _clear_yield(st: _SetupYieldState) -> None:
    with st.cv:
        st.yield_active = False
        st.yield_target = None
        st.cv.notify_all()


def _oldest_live(st: _SetupYieldState) -> AmendRequest | None:
    while st.order:
        rid = st.order[0]
        req = st.pending.get(rid)
        if req is None or req.cancelled:
            st.order.popleft()
            continue
        return req
    return None


def bind_periodic_yield(ctx: PeriodicYieldContext) -> contextvars.Token:
    return _CTX.set(ctx)


def unbind_periodic_yield(token: contextvars.Token) -> None:
    _CTX.reset(token)


def current_periodic_yield() -> PeriodicYieldContext | None:
    return _CTX.get()


@contextmanager
def protected_exchange_section(name: str) -> Iterator[None]:
    """Yield is refused while this section is active on the periodic thread."""
    ctx = _CTX.get()
    if ctx is None:
        yield
        return
    ctx.write_inflight += 1
    previous = ctx.protected_section
    ctx.protected_section = name
    try:
        yield
    finally:
        ctx.write_inflight = max(0, ctx.write_inflight - 1)
        ctx.protected_section = previous


def _reacquire(ctx: PeriodicYieldContext) -> bool:
    hook = _REACQUIRE_HOOK
    if hook is not None and hook() is False:
        ctx.hold.held = False
        return False
    ctx.lock.acquire(blocking=True)
    ctx.hold.held = True
    return True


def _perform_yield(ctx: PeriodicYieldContext, boundary: str) -> dict[str, Any] | None:
    st = _state(ctx.symbol, ctx.live_setup_id)
    with st.cv:
        target = _oldest_live(st)
        if target is None:
            return None
        st.yield_active = True
        st.yield_target = target.request_id
        req = target
    released = False
    try:
        ctx.hold.held = False
        ctx.lock.release()
        released = True
        with st.cv:
            st.cv.notify_all()
        t0 = time.monotonic()
        finished = req.done.wait(yield_wait_timeout_s())
        wait_ms = round((time.monotonic() - t0) * 1000.0, 2)
        if not finished:
            raise CooperativeYieldAbort(
                "amend_wait_timeout",
                {
                    "boundary": boundary,
                    "selected_request_id": req.request_id,
                    "selected_kind": req.kind,
                    "wait_ms": wait_ms,
                    "safe_continuation": False,
                },
            )
        t1 = time.monotonic()
        if not _reacquire(ctx):
            raise CooperativeYieldAbort(
                "reacquire_failed",
                {
                    "boundary": boundary,
                    "selected_request_id": req.request_id,
                    "selected_kind": req.kind,
                    "wait_ms": wait_ms,
                    "safe_continuation": False,
                },
            )
        reacquire_ms = round((time.monotonic() - t1) * 1000.0, 2)
        return {
            "boundary": boundary,
            "selected_request_id": req.request_id,
            "selected_kind": req.kind,
            "wait_ms": wait_ms,
            "reacquire_wait_ms": reacquire_ms,
            "yield_gap_ms": round(wait_ms + reacquire_ms, 2),
            "safe_continuation": True,
            "post_yield_rest_reads": 0,
        }
    finally:
        if not ctx.hold.held:
            _clear_yield(st)
        elif released and ctx.hold.held:
            _clear_yield(st)


def _continuation(doc: dict[str, Any]) -> tuple[bool, str]:
    if not doc:
        return False, "session_missing"
    if doc.get("setup_completed"):
        return False, "setup_completed"
    status = str(doc.get("trade_lifecycle_status") or "").lower()
    if status in {"closed", "terminated", "cancelled"}:
        return False, "trade_lifecycle_terminal"
    if doc.get("real_session_active") or doc.get("pending_entry_session_active"):
        return True, ""
    return False, "session_inactive"


def note_periodic_yield_boundary(
    boundary: str,
    *,
    refetch_positions: bool = False,
    executor: Any = None,
) -> dict[str, Any] | None:
    """At most one yield per periodic tick. Returns refreshed session state.

    ``None`` means the tick keeps its current snapshots. A dict means every
    pre-yield REST snapshot and derived decision must be discarded. Raises
    ``CooperativeYieldAbort`` when the handoff cannot be completed safely.
    """
    ctx = _CTX.get()
    if ctx is None or ctx.yielded or not cooperative_yield_enabled():
        return None
    if ctx.write_inflight:
        ctx.suppressed_boundaries.append(boundary)
        return None
    if not personal_amend_pending(ctx.symbol, ctx.live_setup_id):
        return None
    meta = _perform_yield(ctx, boundary)
    if not meta:
        return None
    ctx.yielded = True
    ctx.last_meta = meta
    if not ctx.hold.held:
        raise CooperativeYieldAbort("lock_not_held_after_yield", meta)
    from .hlm_live_real_store_v1 import load_real_session
    from .hlm_live_store_v1 import load_preview, resolve_live_preview_dir

    doc = load_real_session(ctx.symbol, ctx.live_setup_id, root=ctx.exec_root) or {}
    preview = load_preview(ctx.symbol, ctx.live_setup_id, root=resolve_live_preview_dir())
    reads = 0
    if refetch_positions and executor is not None:
        rec = executor.reconcile_positions(symbol=ctx.symbol)
        reads += 1
        meta["position_refresh"] = rec if isinstance(rec, dict) else {"ok": False}
        if not isinstance(rec, dict) or not rec.get("ok"):
            meta["post_yield_rest_reads"] = reads
            raise CooperativeYieldAbort("post_yield_position_refresh_failed", meta)
        doc = load_real_session(ctx.symbol, ctx.live_setup_id, root=ctx.exec_root) or doc
    meta["post_yield_rest_reads"] = reads
    cont, why = _continuation(doc)
    meta["continue_reconcile"] = cont
    meta["stop_reason"] = why
    ctx.last_meta = meta
    return {
        "yielded": True,
        "boundary": boundary,
        "session": doc,
        "preview": preview,
        "continue_reconcile": cont,
        "stop_reason": why,
        "meta": meta,
    }


def current_yield_meta() -> dict[str, Any]:
    ctx = _CTX.get()
    if ctx is None:
        return {}
    out = dict(ctx.last_meta)
    if ctx.suppressed_boundaries:
        out["suppressed_boundaries"] = list(ctx.suppressed_boundaries)
    out["yielded"] = ctx.yielded
    return out
