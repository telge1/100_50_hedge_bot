"""WS REST confirmation evidence → central position authority (isolated harness only)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from hlm.exchange.bybit.rest.models import ComposedExchangeSnapshot, PositionsReadResult
from hlm.exchange.bybit.rest.snapshot_recovery_port import SnapshotComposeRestRecoveryPort
from hlm.exchange.bybit.websocket.private.recovery_boundary import RestRecoveryScope
from hlm.observability import ComponentId, log_decision
from hlm.positions import CentralPositionAuthority, EvidenceScope, safe_leg_qty, safe_leg_state
from hlm.positions.constants import UNKNOWN
from hlm.positions.defensive import current_evidence_usable

from .ws_rest_confirmation import WsRestConfirmationEvidence, WsRestConfirmationStatus

__all__ = [
    "IsolatedPositionConsumerView",
    "PositionAuthorityIngestResult",
    "find_compose_snapshot_for_evidence",
    "ingest_ws_rest_confirmation_evidence",
]


@dataclass(frozen=True, slots=True)
class IsolatedPositionConsumerView:
    """Defensive read-only snapshot for isolated harness consumers."""

    symbol: str
    live_setup_id: str
    trade_generation: int | str | None
    account_scope: str
    primary_side: str
    connection_generation: int
    notification_correlation_id: str
    confirmation_correlation_id: str | None
    long_qty: str | None
    short_qty: str | None
    long_state: str
    short_state: str
    freshness: str | None
    evidence_usable: bool
    bundle: dict[str, Any]

    @property
    def observation_revision(self) -> float | None:
        ts = self.bundle.get("observation_revision") or self.bundle.get("snapshot_timestamp")
        return float(ts) if ts is not None else None


def _positions_observation_ms(evidence: WsRestConfirmationEvidence) -> int | None:
    for section, obs_ms in evidence.section_observation_exchange_ms:
        if section == RestRecoveryScope.POSITIONS.value:
            return obs_ms
    if evidence.section_observation_exchange_ms:
        return max(ms for _, ms in evidence.section_observation_exchange_ms)
    return evidence.ws_exchange_time_ms


def find_compose_snapshot_for_evidence(
    recovery_port: SnapshotComposeRestRecoveryPort,
    evidence: WsRestConfirmationEvidence,
) -> ComposedExchangeSnapshot | None:
    corr = evidence.confirmation_correlation_id or evidence.notification_correlation_id
    for req, snap in reversed(recovery_port.compose_snapshots):
        if req.correlation_id == corr:
            return snap
    return None


def _failed_reconcile(*, reason: str, transport_status: str) -> dict[str, Any]:
    return {
        "ok": False,
        "reason": reason,
        "positions": None,
        "positions_read": {"ok": False, "transport_status": transport_status, "data_validity": "unknown"},
    }


@dataclass(slots=True)
class PositionAuthorityIngestResult:
    ingested: bool
    consumer_view: IsolatedPositionConsumerView | None
    ingest_bundle: dict[str, Any] | None
    skip_reason: str | None = None


def ingest_ws_rest_confirmation_evidence(
    *,
    authority: CentralPositionAuthority,
    scope: EvidenceScope,
    evidence: WsRestConfirmationEvidence,
    recovery_port: SnapshotComposeRestRecoveryPort | None,
    active_connection_generation: int,
    primary_side: str,
    observation_revision_override: float | None = None,
) -> PositionAuthorityIngestResult:
    """Apply confirmed REST positions to ``CentralPositionAuthority`` when evidence qualifies."""
    sym = scope.normalized_symbol()
    if sym not in {s.upper() for s in evidence.symbols} and evidence.symbols:
        return PositionAuthorityIngestResult(False, None, None, skip_reason="symbol_not_in_evidence")
    if evidence.connection_generation != active_connection_generation:
        return PositionAuthorityIngestResult(False, None, None, skip_reason="stale_connection_generation")
    if evidence.status != WsRestConfirmationStatus.CONFIRMED:
        log_decision(
            ComponentId.POSITION_AUTHORITY,
            event_name="position_authority_ws_rest_skipped",
            message="non-confirmed WS REST evidence not applied",
            decision="skip",
            inputs={
                "status": evidence.status.value,
                "notification_correlation_id": evidence.notification_correlation_id,
                "rejection_reason": evidence.rejection_reason,
            },
        )
        return PositionAuthorityIngestResult(False, None, None, skip_reason=f"status_{evidence.status.value}")

    snap = find_compose_snapshot_for_evidence(recovery_port, evidence) if recovery_port is not None else None
    positions: PositionsReadResult | None = snap.positions if snap is not None else None

    obs_ms = _positions_observation_ms(evidence)
    obs_ts = observation_revision_override
    if obs_ts is None and obs_ms is not None:
        obs_ts = obs_ms / 1000.0
    recv_ts = evidence.rest_completed_at_mono or time.time()

    if positions is None or not positions.ok:
        reason = evidence.rejection_reason or "positions_section_missing"
        bundle = authority.ingest_rest_reconcile(
            scope=scope,
            reconcile=_failed_reconcile(reason=reason, transport_status="confirmation_incomplete"),
            observation_timestamp=obs_ts,
            receive_timestamp=recv_ts,
        )
        view = _consumer_view(
            scope=scope,
            evidence=evidence,
            primary_side=primary_side,
            bundle=bundle,
            connection_generation=active_connection_generation,
        )
        return PositionAuthorityIngestResult(True, view, bundle, skip_reason="failed_positions_read")

    bundle = authority.ingest_positions_read_result(
        scope=scope,
        result=positions,
        observation_timestamp=obs_ts,
        receive_timestamp=recv_ts,
    )
    if obs_ts is not None:
        bundle = dict(bundle)
        bundle["observation_revision"] = obs_ts
        bundle["confirmation_correlation_id"] = evidence.confirmation_correlation_id
        bundle["notification_correlation_id"] = evidence.notification_correlation_id

    view = _consumer_view(
        scope=scope,
        evidence=evidence,
        primary_side=primary_side,
        bundle=bundle,
        connection_generation=active_connection_generation,
    )
    log_decision(
        ComponentId.POSITION_AUTHORITY,
        event_name="position_authority_ws_rest_confirmed",
        message="WS-triggered REST confirmation applied to position authority",
        decision=str(bundle.get("long_state") or UNKNOWN),
        inputs={
            "notification_correlation_id": evidence.notification_correlation_id,
            "confirmation_correlation_id": evidence.confirmation_correlation_id,
            "trade_generation": scope.trade_generation,
            "connection_generation": evidence.connection_generation,
        },
        result={
            "long_state": bundle.get("long_state"),
            "short_state": bundle.get("short_state"),
            "freshness": bundle.get("freshness"),
        },
    )
    return PositionAuthorityIngestResult(True, view, bundle, skip_reason=None)


def _consumer_view(
    *,
    scope: EvidenceScope,
    evidence: WsRestConfirmationEvidence,
    primary_side: str,
    bundle: dict[str, Any],
    connection_generation: int,
) -> IsolatedPositionConsumerView:
    lq = safe_leg_qty(bundle, leg="long")
    sq = safe_leg_qty(bundle, leg="short")
    return IsolatedPositionConsumerView(
        symbol=scope.normalized_symbol(),
        live_setup_id=scope.live_setup_id,
        trade_generation=scope.trade_generation,
        account_scope=scope.account_scope,
        primary_side=primary_side,
        connection_generation=connection_generation,
        notification_correlation_id=evidence.notification_correlation_id,
        confirmation_correlation_id=evidence.confirmation_correlation_id,
        long_qty=str(lq) if lq is not None else None,
        short_qty=str(sq) if sq is not None else None,
        long_state=safe_leg_state(bundle, leg="long"),
        short_state=safe_leg_state(bundle, leg="short"),
        freshness=str(bundle.get("freshness") or ""),
        evidence_usable=current_evidence_usable(bundle),
        bundle=dict(bundle),
    )


__all__ = [
    "IsolatedPositionConsumerView",
    "PositionAuthorityIngestResult",
    "ingest_ws_rest_confirmation_evidence",
]