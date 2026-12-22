"""Central read-only exchange snapshot composition (Phase 2a.6)."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any, Protocol

from hlm.observability import ComponentId, log_decision

from .auth import PrivateReadAuthProbe
from .models import (
    ComposedExchangeSnapshot,
    ExchangeReadOutcome,
    ExchangeSnapshotRequest,
    OpenOrdersQueryScope,
    ReferencePriceReadResult,
    SnapshotSection,
)
from .independent_read_pair import run_independent_read_pair
from .snapshot_legacy import composed_snapshot_to_legacy_bundle_dict


class _SnapshotPort(Protocol):
    def read_instrument_meta(self, symbol: str) -> Any: ...

    def read_reference_price(self, symbol: str) -> tuple[Any, ExchangeReadOutcome]: ...

    def read_positions(self, symbol: str, auth: PrivateReadAuthProbe) -> Any: ...

    def read_open_orders(self, symbol: str, auth: PrivateReadAuthProbe, *, scope: OpenOrdersQueryScope | None = None) -> Any: ...

    def read_wallet(self, auth: PrivateReadAuthProbe, *, account_type: str = "UNIFIED") -> Any: ...

    def read_order_history(self, auth: PrivateReadAuthProbe, scope: Any) -> Any: ...

    def read_execution_history(self, auth: PrivateReadAuthProbe, scope: Any) -> Any: ...


def _mono() -> float:
    return time.monotonic()


_PRIVATE_SECTIONS = frozenset(
    {
        SnapshotSection.POSITIONS,
        SnapshotSection.OPEN_ORDERS,
        SnapshotSection.WALLET,
        SnapshotSection.ORDER_HISTORY,
        SnapshotSection.EXECUTION_HISTORY,
    }
)


def compose_exchange_snapshot(
    port: _SnapshotPort,
    request: ExchangeSnapshotRequest,
    auth: PrivateReadAuthProbe | None,
    *,
    correlation_id: str | None = None,
) -> ComposedExchangeSnapshot:
    """Compose only explicitly requested sections (no automatic history)."""
    started = _mono()
    plan_error = request.validation_error()
    sym = request.symbol.strip().upper()
    needs_private = bool(request.requested_sections & _PRIVATE_SECTIONS)
    if plan_error:
        completed = _mono()
        snap = ComposedExchangeSnapshot(
            symbol=sym,
            request=request,
            started_monotonic=started,
            completed_monotonic=completed,
            correlation_id=correlation_id,
            plan_error=plan_error,
        )
        _log_compose(snap)
        return snap

    instrument = None
    reference_price = None
    positions = None
    open_orders = None
    wallet = None
    order_history = None
    execution_history = None

    if SnapshotSection.INSTRUMENT in request.requested_sections:
        instrument = port.read_instrument_meta(sym)

    if SnapshotSection.REFERENCE_PRICE in request.requested_sections:
        t0 = _mono()
        price, outcome = port.read_reference_price(sym)
        reference_price = ReferencePriceReadResult(
            outcome=outcome,
            price=price,
            fetched_at_monotonic=t0,
            message=None if outcome == ExchangeReadOutcome.SUCCESS else outcome.value,
        )

    if needs_private and auth is None:
        blocked = _auth_blocked_private_results(sym, request)
        positions = blocked.get(SnapshotSection.POSITIONS)
        open_orders = blocked.get(SnapshotSection.OPEN_ORDERS)
        wallet = blocked.get(SnapshotSection.WALLET)
        order_history = blocked.get(SnapshotSection.ORDER_HISTORY)
        execution_history = blocked.get(SnapshotSection.EXECUTION_HISTORY)
    elif auth is not None:
        want_positions = SnapshotSection.POSITIONS in request.requested_sections
        want_open_orders = SnapshotSection.OPEN_ORDERS in request.requested_sections
        scope = request.open_orders_scope
        if want_positions and want_open_orders:
            positions, open_orders = run_independent_read_pair(
                lambda: port.read_positions(sym, auth),
                lambda: port.read_open_orders(sym, auth, scope=scope),
            )
        else:
            if want_positions:
                positions = port.read_positions(sym, auth)
            if want_open_orders:
                open_orders = port.read_open_orders(sym, auth, scope=scope)
        if SnapshotSection.WALLET in request.requested_sections:
            wallet = port.read_wallet(auth, account_type=request.wallet_account_type)
        if SnapshotSection.ORDER_HISTORY in request.requested_sections and request.order_history_scope:
            order_history = port.read_order_history(auth, request.order_history_scope)
        if SnapshotSection.EXECUTION_HISTORY in request.requested_sections and request.execution_history_scope:
            execution_history = port.read_execution_history(auth, request.execution_history_scope)

    completed = _mono()
    snap = ComposedExchangeSnapshot(
        symbol=sym,
        request=request,
        started_monotonic=started,
        completed_monotonic=completed,
        correlation_id=correlation_id,
        instrument=instrument,
        reference_price=reference_price,
        positions=positions,
        open_orders=open_orders,
        wallet=wallet,
        order_history=order_history,
        execution_history=execution_history,
    )
    _log_compose(snap)
    return snap


def _auth_blocked_private_results(
    sym: str,
    request: ExchangeSnapshotRequest,
) -> dict[SnapshotSection, Any]:
    from .models import (
        ExecutionHistoryReadResult,
        HistoryQueryScope,
        OpenOrdersQueryScope,
        OpenOrdersReadResult,
        OrderHistoryReadResult,
        PositionsReadResult,
        WalletReadResult,
    )

    msg = "auth_probe_missing"
    out: dict[SnapshotSection, Any] = {}
    if SnapshotSection.POSITIONS in request.requested_sections:
        out[SnapshotSection.POSITIONS] = PositionsReadResult(
            outcome=ExchangeReadOutcome.AUTH_BLOCKED,
            symbol=sym,
            message=msg,
        )
    if SnapshotSection.OPEN_ORDERS in request.requested_sections:
        out[SnapshotSection.OPEN_ORDERS] = OpenOrdersReadResult(
            outcome=ExchangeReadOutcome.AUTH_BLOCKED,
            symbol=sym,
            message=msg,
            scope=request.open_orders_scope or OpenOrdersQueryScope(symbol=sym),
        )
    if SnapshotSection.WALLET in request.requested_sections:
        out[SnapshotSection.WALLET] = WalletReadResult(
            outcome=ExchangeReadOutcome.AUTH_BLOCKED,
            account_type=request.wallet_account_type,
            message=msg,
        )
    if SnapshotSection.ORDER_HISTORY in request.requested_sections:
        scope = request.order_history_scope or HistoryQueryScope(symbol=sym)
        out[SnapshotSection.ORDER_HISTORY] = OrderHistoryReadResult(
            outcome=ExchangeReadOutcome.AUTH_BLOCKED,
            symbol=sym,
            scope=scope,
            message=msg,
        )
    if SnapshotSection.EXECUTION_HISTORY in request.requested_sections:
        scope = request.execution_history_scope or HistoryQueryScope(symbol=sym)
        out[SnapshotSection.EXECUTION_HISTORY] = ExecutionHistoryReadResult(
            outcome=ExchangeReadOutcome.AUTH_BLOCKED,
            symbol=sym,
            scope=scope,
            message=msg,
        )
    return out


def _log_compose(snap: ComposedExchangeSnapshot) -> None:
    req = snap.request
    duration_ms = snap.observation_interval_ms
    log_decision(
        ComponentId.REST_ADAPTER,
        event_name="rest_compose_exchange_snapshot",
        message="exchange snapshot composition completed",
        decision="accept" if snap.required_data_complete else "reject",
        rejection_reason=snap.plan_error,
        inputs={
            "symbol": snap.symbol,
            "correlation_id": snap.correlation_id,
            "requested_sections": sorted(s.value for s in req.requested_sections),
            "required_sections": sorted(s.value for s in req.required_sections),
        },
        result={
            "required_data_complete": snap.required_data_complete,
            "successful_sections": [s.value for s in snap.successful_sections],
            "failed_sections": [s.value for s in snap.failed_sections],
            "incomplete_sections": [s.value for s in snap.incomplete_sections],
            "observation_interval_ms": duration_ms,
            "plan_error": snap.plan_error,
        },
        duration_ms=duration_ms,
    )


def legacy_bundle_dict_from_composed(
    snap: ComposedExchangeSnapshot,
    *,
    authoritative: bool = True,
) -> dict[str, Any]:
    """Bridge helper — fail-closed when ``authoritative`` and required data incomplete."""
    return composed_snapshot_to_legacy_bundle_dict(snap, authoritative=authoritative)