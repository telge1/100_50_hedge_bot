"""Injectable hooks for private WS entry-fill matching and ingestion wake (dashboard wiring)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

IngestWsMessage = Callable[..., list[Any]]
TraceAccountingFlow = Callable[..., None]
TraceEmit = Callable[..., None]
RecordMatchResult = Callable[..., None]
ResolveActionForLink = Callable[[str, str], str | None]
ClassifyEventOwnership = Callable[..., dict[str, Any]]
OrderBelongsToSetup = Callable[[str, str], bool]
ResolveTagForOrderLink = Callable[[str, str], str | None]
LiveEntryRef = Callable[[], str]


@dataclass
class PrivateWebsocketRuntimePorts:
    ingest_ws_message: IngestWsMessage | None = None
    trace_accounting_flow: TraceAccountingFlow | None = None
    trace_emit: TraceEmit | None = None
    record_match_result: RecordMatchResult | None = None
    resolve_action_for_link: ResolveActionForLink | None = None
    classify_event_ownership: ClassifyEventOwnership | None = None
    order_belongs_to_setup: OrderBelongsToSetup | None = None
    resolve_tag_for_order_link: ResolveTagForOrderLink | None = None
    live_entry_ref: LiveEntryRef | None = None
    extras: dict[str, Any] = field(default_factory=dict)


_PORTS = PrivateWebsocketRuntimePorts()


def private_websocket_runtime_ports() -> PrivateWebsocketRuntimePorts:
    return _PORTS


def install_private_websocket_runtime_ports(
    *,
    ingest_ws_message: IngestWsMessage | None = None,
    trace_accounting_flow: TraceAccountingFlow | None = None,
    trace_emit: TraceEmit | None = None,
    record_match_result: RecordMatchResult | None = None,
    resolve_action_for_link: ResolveActionForLink | None = None,
    classify_event_ownership: ClassifyEventOwnership | None = None,
    order_belongs_to_setup: OrderBelongsToSetup | None = None,
    resolve_tag_for_order_link: ResolveTagForOrderLink | None = None,
    live_entry_ref: LiveEntryRef | None = None,
    **extras: Any,
) -> None:
    global _PORTS
    if ingest_ws_message is not None:
        _PORTS.ingest_ws_message = ingest_ws_message
    if trace_accounting_flow is not None:
        _PORTS.trace_accounting_flow = trace_accounting_flow
    if trace_emit is not None:
        _PORTS.trace_emit = trace_emit
    if record_match_result is not None:
        _PORTS.record_match_result = record_match_result
    if resolve_action_for_link is not None:
        _PORTS.resolve_action_for_link = resolve_action_for_link
    if classify_event_ownership is not None:
        _PORTS.classify_event_ownership = classify_event_ownership
    if order_belongs_to_setup is not None:
        _PORTS.order_belongs_to_setup = order_belongs_to_setup
    if resolve_tag_for_order_link is not None:
        _PORTS.resolve_tag_for_order_link = resolve_tag_for_order_link
    if live_entry_ref is not None:
        _PORTS.live_entry_ref = live_entry_ref
    _PORTS.extras.update(extras)


def _require(name: str) -> Any:
    fn = getattr(_PORTS, name, None)
    if fn is None:
        raise RuntimeError(f"private_websocket_runtime_port_missing:{name}")
    return fn


def ingest_ws_message(message: dict[str, Any], *, seen_exec_ids: set[str]) -> list[Any]:
    return _require("ingest_ws_message")(message, seen_exec_ids=seen_exec_ids)


def trace_accounting_flow(**kwargs: Any) -> None:
    fn = _PORTS.trace_accounting_flow
    if not callable(fn):
        return
    try:
        fn(**kwargs)
    except Exception:
        pass


def trace_emit(**kwargs: Any) -> None:
    fn = _PORTS.trace_emit
    if not callable(fn):
        return
    try:
        fn(**kwargs)
    except Exception:
        pass


def record_match_result(**kwargs: Any) -> None:
    fn = _PORTS.record_match_result
    if not callable(fn):
        return
    try:
        fn(**kwargs)
    except Exception:
        pass


def resolve_action_for_link(order_link_id: str, setup_id: str) -> str | None:
    return _require("resolve_action_for_link")(order_link_id, setup_id)


def classify_event_ownership(**kwargs: Any) -> dict[str, Any]:
    return _require("classify_event_ownership")(**kwargs)


def order_belongs_to_setup(order_link_id: str, setup_id: str) -> bool:
    return bool(_require("order_belongs_to_setup")(order_link_id, setup_id))


def resolve_tag_for_order_link(setup_id: str, order_link_id: str) -> str | None:
    return _require("resolve_tag_for_order_link")(setup_id, order_link_id)


def live_entry_ref() -> str:
    fn = _PORTS.live_entry_ref
    if callable(fn):
        return str(fn())
    return "live-entry"