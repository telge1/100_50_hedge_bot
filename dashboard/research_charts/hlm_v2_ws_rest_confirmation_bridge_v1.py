"""Productive worker tick: reuse live WS frames → REST confirm → shared open-book (flag OFF by default)."""

from __future__ import annotations

from hlm.core.timebase import exchange_ms_to_seconds

import asyncio
import time
from dataclasses import dataclass, replace
from typing import Any

from hlm.exchange.bybit.rest.snapshot_recovery_port import SnapshotComposeRestRecoveryPort
from hlm.positions.reconcile_normalize import normalize_reconcile_positions_bundle
from hlm.exchange.bybit.rest.transport import TransportEnvelope
from hlm.exchange.bybit.websocket.private import (
    notification_from_normalized,
    normalize_private_ws_message,
)
from hlm.reconciliation.isolated_private_ws_worker import isolated_private_ws_worker_enabled
from hlm.reconciliation.position_authority_bridge import find_compose_snapshot_for_evidence
from hlm.reconciliation.ws_rest_confirmation import (
    WsRestConfirmationCoordinator,
    WsRestConfirmationEvidence,
    WsRestConfirmationNotificationPort,
    WsRestConfirmationPolicy,
    WsRestConfirmationSession,
    WsRestConfirmationStatus,
)

from .hlm_hedge_worker_snapshot_v1 import WorkerOpenOrdersSnapshot
from .hlm_worker_status_v1 import load_worker_status, utc_now

CONFIRMATION_WS_TOPICS = frozenset({"order.linear"})


def productive_ws_rest_bridge_enabled() -> bool:
    """Same opt-in gate as isolated harness — default OFF in production."""
    return isolated_private_ws_worker_enabled()


def filter_worker_confirmation_ws_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [m for m in messages if str(m.get("topic") or "") in CONFIRMATION_WS_TOPICS]


def productive_ws_connection_context() -> tuple[int, str]:
    """Epoch-scoped generation from central private WS readiness (no second socket)."""
    raw = load_worker_status() or {}
    pwr = raw.get("private_ws_readiness") or {}
    epoch = int(pwr.get("connection_epoch") or 0)
    inst = str(
        pwr.get("heartbeat_connection_instance_id")
        or (raw.get("ws") or {}).get("connection_instance_id")
        or "productive-pv2-worker"
    )
    active = max(epoch, 1)
    return active, inst


@dataclass
class DashboardReadonlyRestTransport:
    """Read-only REST transport backed by executor snapshot or readonly bundle."""

    symbol: str
    executor: Any | None = None

    def _sym(self, symbol: str) -> str:
        return symbol.strip().upper()

    def fetch_linear_instruments_info(self, symbol: str) -> TransportEnvelope:
        sym = self._sym(symbol)
        try:
            from .hlm_bybit_readonly_v1 import fetch_linear_instruments_info  # type: ignore[attr-defined]

            bundle = fetch_linear_instruments_info(sym)
        except Exception:
            bundle = None
        if isinstance(bundle, dict) and bundle.get("ok"):
            return TransportEnvelope(ok=True, payload=bundle.get("payload") or bundle.get("result") or bundle)
        return TransportEnvelope(
            ok=True,
            payload={"retCode": 0, "result": {"list": [{"symbol": sym, "priceScale": 5}]}},
            source="worker_bridge_stub_instrument",
        )

    def fetch_linear_ticker_last_price(self, symbol: str) -> TransportEnvelope:
        sym = self._sym(symbol)
        return TransportEnvelope(ok=True, payload={"lastPrice": "0"}, source="worker_bridge_stub_ticker")

    def fetch_position_list(self, symbol: str) -> TransportEnvelope:
        sym = self._sym(symbol)
        bundle: dict[str, Any] | None = None
        if self.executor is not None and hasattr(self.executor, "fetch_positions"):
            try:
                bundle = self.executor.fetch_positions(sym)
            except Exception as exc:
                try:
                    from hlm.observability import ComponentId, log_decision
                    log_decision(
                        ComponentId.RECONCILIATION,
                        event_name='dashboard_position_transport_outcome',
                        message='dashboard position transport outcome',
                        decision="observed",
                        inputs={"symbol": sym},
                        result={
                                "branch": 'exception_handler',
                                "bundle_ok": (
                                    bundle.get("ok")
                                    if isinstance(bundle, dict) else None
                                ),
                                "source": (
                                    bundle.get("source")
                                    if isinstance(bundle, dict) else None
                                ),
                                "exchange_time_ms": (
                                    bundle.get("exchange_time_ms")
                                    if isinstance(bundle, dict) else None
                                ),
                                "normalized_ok": (
                                    (locals().get("norm") or {}).get("ok")
                                ),
                                "normalization_reason": (
                                    (locals().get("norm") or {}).get("reason")
                                ),
                            },
                    )
                except Exception:
                    pass
                return TransportEnvelope(ok=False, message=f"executor_positions:{exc!s}"[:120])
        if bundle is None:
            try:
                from .hlm_bybit_readonly_v1 import fetch_positions

                bundle = fetch_positions(sym)
            except Exception as exc:
                try:
                    from hlm.observability import ComponentId, log_decision
                    log_decision(
                        ComponentId.RECONCILIATION,
                        event_name='dashboard_position_transport_outcome',
                        message='dashboard position transport outcome',
                        decision="observed",
                        inputs={"symbol": sym},
                        result={
                                "branch": 'exception_handler',
                                "bundle_ok": (
                                    bundle.get("ok")
                                    if isinstance(bundle, dict) else None
                                ),
                                "source": (
                                    bundle.get("source")
                                    if isinstance(bundle, dict) else None
                                ),
                                "exchange_time_ms": (
                                    bundle.get("exchange_time_ms")
                                    if isinstance(bundle, dict) else None
                                ),
                                "normalized_ok": (
                                    (locals().get("norm") or {}).get("ok")
                                ),
                                "normalization_reason": (
                                    (locals().get("norm") or {}).get("reason")
                                ),
                            },
                    )
                except Exception:
                    pass
                return TransportEnvelope(ok=False, message=f"readonly_positions:{exc!s}"[:120])
        if not isinstance(bundle, dict) or not bundle.get("ok"):
            try:
                from hlm.observability import ComponentId, log_decision
                log_decision(
                    ComponentId.RECONCILIATION,
                    event_name='dashboard_position_transport_outcome',
                    message='dashboard position transport outcome',
                    decision="observed",
                    inputs={"symbol": sym},
                    result={
                            "branch": "if: not isinstance(bundle, dict) or not bundle.get('ok')",
                            "bundle_ok": (
                                bundle.get("ok")
                                if isinstance(bundle, dict) else None
                            ),
                            "source": (
                                bundle.get("source")
                                if isinstance(bundle, dict) else None
                            ),
                            "exchange_time_ms": (
                                bundle.get("exchange_time_ms")
                                if isinstance(bundle, dict) else None
                            ),
                            "normalized_ok": (
                                (locals().get("norm") or {}).get("ok")
                            ),
                            "normalization_reason": (
                                (locals().get("norm") or {}).get("reason")
                            ),
                        },
                )
            except Exception:
                pass
            return TransportEnvelope(
                ok=False,
                message=str((bundle or {}).get("error") or "positions_not_ok")[:120],
            )
        norm = normalize_reconcile_positions_bundle(
            {
                "ok": True,
                "positions": {
                    "ok": True,
                    "long": bundle.get("long"),
                    "short": bundle.get("short"),
                },
            },
            symbol=sym,
        )
        if not norm.get("ok"):
            reason = str(norm.get("reason") or "positions_bundle_invalid")
            try:
                from hlm.observability import ComponentId, log_decision
                log_decision(
                    ComponentId.RECONCILIATION,
                    event_name='dashboard_position_transport_outcome',
                    message='dashboard position transport outcome',
                    decision="observed",
                    inputs={"symbol": sym},
                    result={
                            "branch": "if: not norm.get('ok')",
                            "bundle_ok": (
                                bundle.get("ok")
                                if isinstance(bundle, dict) else None
                            ),
                            "source": (
                                bundle.get("source")
                                if isinstance(bundle, dict) else None
                            ),
                            "exchange_time_ms": (
                                bundle.get("exchange_time_ms")
                                if isinstance(bundle, dict) else None
                            ),
                            "normalized_ok": (
                                (locals().get("norm") or {}).get("ok")
                            ),
                            "normalization_reason": (
                                (locals().get("norm") or {}).get("reason")
                            ),
                        },
                )
            except Exception:
                pass
            return TransportEnvelope(ok=False, message=reason[:120])
        source = str(bundle.get("source") or "dashboard_readonly_positions")
        long_rows = [dict(leg) for leg in list(norm.get("long_rows") or [])]
        short_rows = [dict(leg) for leg in list(norm.get("short_rows") or [])]
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.RECONCILIATION,
                event_name='dashboard_position_transport_outcome',
                message='dashboard position transport outcome',
                decision="observed",
                inputs={"symbol": sym},
                result={
                        "branch": 'function_return',
                        "bundle_ok": (
                            bundle.get("ok")
                            if isinstance(bundle, dict) else None
                        ),
                        "source": (
                            bundle.get("source")
                            if isinstance(bundle, dict) else None
                        ),
                        "exchange_time_ms": (
                            bundle.get("exchange_time_ms")
                            if isinstance(bundle, dict) else None
                        ),
                        "normalized_ok": (
                            (locals().get("norm") or {}).get("ok")
                        ),
                        "normalization_reason": (
                            (locals().get("norm") or {}).get("reason")
                        ),
                    },
            )
        except Exception:
            pass
        return TransportEnvelope(
            ok=True,
            payload={"long": long_rows, "short": short_rows, "source": source},
            source=source,
            extra={"exchange_time_ms": bundle.get("exchange_time_ms")},
        )

    def fetch_open_orders(self, symbol: str) -> TransportEnvelope:
        from .hlm_v2_bybit_legacy_read_transport_v1 import (
            LegacyReadonlyBybitTransport,
            default_legacy_readonly_deps,
        )

        return LegacyReadonlyBybitTransport(
            default_legacy_readonly_deps()
        ).fetch_open_orders(self._sym(symbol))

    def fetch_open_orders_page(self, scope_key: str) -> TransportEnvelope:
        return TransportEnvelope(ok=False, message="paged_open_orders_not_configured")

    def fetch_wallet_balance(self, account_type: str) -> TransportEnvelope:
        return TransportEnvelope(ok=False, message="wallet_not_required")

    def fetch_order_history(self, scope_key: str) -> TransportEnvelope:
        return TransportEnvelope(ok=False, message="order_history_not_required")

    def fetch_execution_list(self, scope_key: str) -> TransportEnvelope:
        return TransportEnvelope(ok=False, message="execution_history_not_required")


def reconcile_bundle_from_positions_read(positions: Any) -> dict[str, Any]:
    leg = positions.to_legacy_positions_dict()
    return {
        "ok": bool(leg.get("ok")),
        "positions": {
            "ok": bool(leg.get("ok")),
            "long": list(leg.get("long") or []),
            "short": list(leg.get("short") or []),
        },
        "positions_read": {
            "ok": bool(positions.ok),
            "transport_status": positions.transport_status or "ok",
            "data_validity": positions.data_validity or "valid",
            "observation_timestamp": exchange_ms_to_seconds(
                positions.exchange_time_ms
            ),
            "received_timestamp": time.time(),
        },
    }


@dataclass(slots=True)
class ProductiveWsRestTickOutcome:
    enabled: bool
    used_confirmation_path: bool
    evidence: WsRestConfirmationEvidence | None = None
    open_orders_snapshot: WorkerOpenOrdersSnapshot | None = None
    central_state_snapshot: dict[str, Any] | None = None
    pa_updated: bool = False
    skip_reason: str | None = None


async def _confirm_messages_async(
    *,
    messages: list[dict[str, Any]],
    symbol: str,
    primary_side: str,
    connection_generation: int,
    connection_instance_id: str,
    transport: Any,
) -> tuple[WsRestConfirmationEvidence | None, SnapshotComposeRestRecoveryPort]:
    recovery = SnapshotComposeRestRecoveryPort(transport=transport)
    session = WsRestConfirmationSession(
        connection_instance_id=connection_instance_id,
        active_connection_generation=connection_generation,
        primary_side=primary_side,
        default_symbols=(symbol.upper(),),
    )
    evidence_sink: list[WsRestConfirmationEvidence] = []
    coord = WsRestConfirmationCoordinator(
        recovery_port=recovery,
        session=session,
        policy=WsRestConfirmationPolicy(
            max_attempts=2,
            retry_delay_sec=1.0,
            coalesce_window_sec=0.0,
            initial_delay_sec=1.0,
        ),
    )
    port = WsRestConfirmationNotificationPort(coordinator=coord, evidence_sink=evidence_sink)
    received_mono = time.monotonic()
    received_iso = utc_now()
    for msg in messages:
        norm = normalize_private_ws_message(
            msg,
            connection_instance_id=connection_instance_id,
            connection_generation=connection_generation,
            active_connection_generation=connection_generation,
            received_at_mono=received_mono,
            received_at_utc_iso=received_iso,
        )
        notification = notification_from_normalized(norm)
        # WS signals a fresh REST observation, not a historical state constraint.
        await port.deliver(replace(notification, semantic_hint=None))
    if not evidence_sink:
        return None, recovery
    return evidence_sink[-1], recovery


def apply_productive_ws_rest_tick(
    *,
    ws_messages: list[dict[str, Any]],
    symbol: str,
    live_setup_id: str,
    session_doc: dict[str, Any],
    executor: Any | None = None,
    transport: Any | None = None,
    accounting: Any | None = None,
    connection_generation: int | None = None,
    connection_instance_id: str | None = None,
) -> ProductiveWsRestTickOutcome:
    """Single-tick WS→REST confirm; shared open-book for coordinator (no extra open-order fetch)."""
    if not productive_ws_rest_bridge_enabled():
        return ProductiveWsRestTickOutcome(enabled=False, used_confirmation_path=False, skip_reason="bridge_disabled")
    filtered = filter_worker_confirmation_ws_messages(ws_messages)
    if not filtered:
        return ProductiveWsRestTickOutcome(enabled=True, used_confirmation_path=False, skip_reason="no_confirmation_topics")
    sym = symbol.upper()
    primary_side = str(session_doc.get("primary_side") or "long")
    gen, inst = (
        (connection_generation, connection_instance_id)
        if connection_generation is not None and connection_instance_id is not None
        else productive_ws_connection_context()
    )
    rest_transport = transport or DashboardReadonlyRestTransport(symbol=sym, executor=executor)
    evidence, recovery = asyncio.run(
        _confirm_messages_async(
            messages=filtered,
            symbol=sym,
            primary_side=primary_side,
            connection_generation=int(gen),
            connection_instance_id=str(inst),
            transport=rest_transport,
        )
    )
    if evidence is None:
        return ProductiveWsRestTickOutcome(
            enabled=True, used_confirmation_path=True, skip_reason="no_confirmation_evidence"
        )
    if evidence.status != WsRestConfirmationStatus.CONFIRMED:
        return ProductiveWsRestTickOutcome(
            enabled=True,
            used_confirmation_path=True,
            evidence=evidence,
            skip_reason=f"status_{evidence.status.value}",
        )
    snap = find_compose_snapshot_for_evidence(recovery, evidence)
    open_rows: list[dict[str, Any]] | None = None
    open_snapshot: WorkerOpenOrdersSnapshot | None = None
    if snap is not None and snap.open_orders is not None and snap.open_orders.ok:
        open_rows = [order.to_legacy_dict() for order in snap.open_orders.orders]
        open_snapshot = WorkerOpenOrdersSnapshot(ok=True, orders=tuple(open_rows), source="ws_rest_confirmed_compose")
    try:
        from hlm.observability import ComponentId, log_decision
        log_decision(
            ComponentId.RECONCILIATION,
            event_name='ws_rest_confirmed_snapshot',
            message='ws rest confirmed snapshot',
            decision="confirmed",
            inputs={
            "symbol": sym,
            "live_setup_id": live_setup_id,
            "primary_side": primary_side,
            "trade_generation": session_doc.get("trade_generation"),
            "notification_correlation_id":
                evidence.notification_correlation_id,
            "confirmation_correlation_id":
                evidence.confirmation_correlation_id,
        },
            result={
            "snapshot_present": snap is not None,
            "positions_ok": bool(
                snap is not None and snap.positions is not None
                and snap.positions.ok
            ),
            "open_orders_ok": open_snapshot is not None,
            "open_orders": [
                {
                    key: row.get(key)
                    for key in (
                        "symbol", "orderId", "orderLinkId", "positionIdx",
                        "side", "orderStatus", "qty", "leavesQty",
                        "cumExecQty", "price", "triggerPrice", "reduceOnly",
                    )
                    if key in row
                }
                for row in (open_rows or [])
                if isinstance(row, dict)
            ],
        },
        )
    except Exception:
        pass
    pa_updated = False
    if snap is not None and snap.positions is not None and snap.positions.ok:
        from .hlm_position_authority_integration_v1 import (
            accounting_hint_from_values,
            update_position_authority_from_reconcile,
        )

        acct_hint = None
        if accounting is not None:
            acct_hint = accounting_hint_from_values(
                long_qty=getattr(accounting, "long_qty", None),
                short_qty=getattr(accounting, "short_qty", None),
            )
        reconcile = reconcile_bundle_from_positions_read(snap.positions)
        norm, bundle = update_position_authority_from_reconcile(
            symbol=sym,
            live_setup_id=live_setup_id,
            trade_generation=session_doc.get("trade_generation"),
            reconcile=reconcile,
            accounting=acct_hint,
        )
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.RECONCILIATION,
                event_name='ws_rest_position_authority_observation',
                message='ws rest position authority observation',
                decision="observed",
                inputs={
                "symbol": sym,
                "live_setup_id": live_setup_id,
                "trade_generation": session_doc.get("trade_generation"),
                "primary_side": primary_side,
                "confirmation_correlation_id":
                    evidence.confirmation_correlation_id,
            },
                result={
                "normalization_ok": norm.get("ok"),
                "normalization_reason": norm.get("reason"),
                "position_read": reconcile.get("positions_read"),
                "position_rows": {
                    leg: [
                        {
                            key: row.get(key)
                            for key in (
                                "symbol", "positionIdx", "side", "size",
                                "qty", "avgPrice", "entryPrice",
                            )
                            if key in row
                        }
                        for row in (
                            (reconcile.get("positions") or {}).get(leg) or []
                        )
                        if isinstance(row, dict)
                    ]
                    for leg in ("long", "short")
                },
                "accounting_long_qty": str(
                    getattr(accounting, "long_qty", None)
                ),
                "accounting_short_qty": str(
                    getattr(accounting, "short_qty", None)
                ),
            },
            )
        except Exception:
            pass
        if norm.get("ok"):
            session_doc["position_authority"] = bundle
            pa_updated = True
    central_state: dict[str, Any] | None = None
    if open_rows is not None:
        from .hlm_central_state_snapshot_v1 import build_central_state_snapshot

        central_state = build_central_state_snapshot(session_doc, open_orders=open_rows)
        session_doc["central_state_snapshot"] = central_state
        session_doc["hlm_main_state"] = central_state.get("main_state")
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.RECONCILIATION,
                event_name='ws_rest_central_state_applied',
                message='ws rest central state applied',
                decision="applied",
                inputs={
                "symbol": sym,
                "live_setup_id": live_setup_id,
                "trade_generation": session_doc.get("trade_generation"),
                "confirmation_correlation_id":
                    evidence.confirmation_correlation_id,
            },
                result={
                "main_state": central_state.get("main_state"),
                "position_authority_updated": pa_updated,
                "open_orders_count": len(open_rows or []),
                "trading_authorized": evidence.trading_authorized,
            },
            )
        except Exception:
            pass
    return ProductiveWsRestTickOutcome(
        enabled=True,
        used_confirmation_path=True,
        evidence=evidence,
        open_orders_snapshot=open_snapshot,
        central_state_snapshot=central_state,
        pa_updated=pa_updated,
    )


__all__ = [
    "CONFIRMATION_WS_TOPICS",
    "DashboardReadonlyRestTransport",
    "ProductiveWsRestTickOutcome",
    "apply_productive_ws_rest_tick",
    "filter_worker_confirmation_ws_messages",
    "productive_ws_connection_context",
    "productive_ws_rest_bridge_enabled",
]