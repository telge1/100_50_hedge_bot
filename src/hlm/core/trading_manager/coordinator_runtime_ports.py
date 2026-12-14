"""Injectable coordinator runtime hooks (persistence, trace, order identity).

Production and enforcement-on paths require wired ports (dashboard shim on import).
"""

from __future__ import annotations

COORDINATOR_PORT_MISSING_MUTATE = "coordinator_runtime_port_missing:mutate_real_session"
COORDINATOR_PORT_MISSING_PERSIST = "coordinator_runtime_port_missing:persist_real_session_patch"
COORDINATOR_PORT_MISSING_ENTRY_LINK = "coordinator_runtime_port_missing:entry_order_link_identity"

from dataclasses import dataclass, field
from typing import Any, Callable

MutateRealSession = Callable[..., dict[str, Any]]
PersistRealSessionPatch = Callable[..., Any]
TraceHook = Callable[..., None]
ResolveEntryOrderLinkGeneration = Callable[[dict[str, Any]], Any]
SetupOrderLinkId = Callable[..., str]


@dataclass
class CoordinatorRuntimePorts:
    mutate_real_session: MutateRealSession | None = None
    persist_real_session_patch: PersistRealSessionPatch | None = None
    session_revision_stale_error_type: type[BaseException] | None = None
    trace_pending_intent_transition: TraceHook | None = None
    trace_coordinator_write_gate: TraceHook | None = None
    trace_trade_coordinator_shadow: TraceHook | None = None
    bind_trace_context: TraceHook | None = None
    resolve_entry_order_link_generation: ResolveEntryOrderLinkGeneration | None = None
    setup_order_link_id: SetupOrderLinkId | None = None
    evaluate_trade_coordinator_hook: Callable[..., dict[str, Any]] | None = None
    extras: dict[str, Any] = field(default_factory=dict)


_PORTS = CoordinatorRuntimePorts()


def coordinator_runtime_ports() -> CoordinatorRuntimePorts:
    return _PORTS


def mutate_real_session_port_ready(ports: CoordinatorRuntimePorts | None = None) -> bool:
    p = ports if ports is not None else _PORTS
    return p.mutate_real_session is not None


def persist_real_session_patch_port_ready(ports: CoordinatorRuntimePorts | None = None) -> bool:
    p = ports if ports is not None else _PORTS
    return p.persist_real_session_patch is not None


def entry_order_link_identity_ports_ready(ports: CoordinatorRuntimePorts | None = None) -> bool:
    p = ports if ports is not None else _PORTS
    return p.resolve_entry_order_link_generation is not None and p.setup_order_link_id is not None


def install_coordinator_runtime_ports(
    *,
    mutate_real_session: MutateRealSession | None = None,
    persist_real_session_patch: PersistRealSessionPatch | None = None,
    session_revision_stale_error_type: type[BaseException] | None = None,
    trace_pending_intent_transition: TraceHook | None = None,
    trace_coordinator_write_gate: TraceHook | None = None,
    trace_trade_coordinator_shadow: TraceHook | None = None,
    bind_trace_context: TraceHook | None = None,
    resolve_entry_order_link_generation: ResolveEntryOrderLinkGeneration | None = None,
    setup_order_link_id: SetupOrderLinkId | None = None,
    evaluate_trade_coordinator_hook: Callable[..., dict[str, Any]] | None = None,
    **extras: Any,
) -> None:
    global _PORTS
    if mutate_real_session is not None:
        _PORTS.mutate_real_session = mutate_real_session
    if persist_real_session_patch is not None:
        _PORTS.persist_real_session_patch = persist_real_session_patch
    if session_revision_stale_error_type is not None:
        _PORTS.session_revision_stale_error_type = session_revision_stale_error_type
    if trace_pending_intent_transition is not None:
        _PORTS.trace_pending_intent_transition = trace_pending_intent_transition
    if trace_coordinator_write_gate is not None:
        _PORTS.trace_coordinator_write_gate = trace_coordinator_write_gate
    if trace_trade_coordinator_shadow is not None:
        _PORTS.trace_trade_coordinator_shadow = trace_trade_coordinator_shadow
    if bind_trace_context is not None:
        _PORTS.bind_trace_context = bind_trace_context
    if resolve_entry_order_link_generation is not None:
        _PORTS.resolve_entry_order_link_generation = resolve_entry_order_link_generation
    if setup_order_link_id is not None:
        _PORTS.setup_order_link_id = setup_order_link_id
    if evaluate_trade_coordinator_hook is not None:
        _PORTS.evaluate_trade_coordinator_hook = evaluate_trade_coordinator_hook
    if extras:
        _PORTS.extras.update(extras)