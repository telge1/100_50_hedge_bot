"""Central position authority port (in-process store; foundation only)."""

from __future__ import annotations

import time
from typing import Any

from hlm.observability import ComponentId, log_decision

from .models import EvidenceScope, PositionAuthoritySnapshot
from hlm.exchange.bybit.rest.models import PositionsReadResult

from .rest_apply import apply_rest_reconcile_ingest
from .v2_evidence import reconcile_dict_from_positions_read


class CentralPositionAuthority:
    """
    Single in-process confirmed observation store keyed by ``EvidenceScope``.

    Legacy ``hlm_position_authority_v1._CONFIRMED_STORE`` remains production authority
    until an explicit consumer cutover adapter is authorized.
    """

    def __init__(self) -> None:
        self._store: dict[str, dict[str, Any]] = {}

    def clear(self) -> None:
        self._store.clear()

    def _prev_bundle(self, scope: EvidenceScope) -> dict[str, Any] | None:
        entry = self._store.get(scope.store_key())
        if not isinstance(entry, dict):
            return None
        bundle = entry.get("bundle")
        return dict(bundle) if isinstance(bundle, dict) else None

    def ingest_rest_reconcile(
        self,
        *,
        scope: EvidenceScope,
        reconcile: dict[str, Any] | None,
        accounting: dict[str, Any] | None = None,
        ws_position_hint: dict[str, Any] | None = None,
        ws_execution_hint: dict[str, Any] | None = None,
        normalized: dict[str, Any] | None = None,
        snapshot_timestamp: float | None = None,
        observation_timestamp: float | None = None,
        receive_timestamp: float | None = None,
        max_ws_age_sec: float = 30.0,
    ) -> dict[str, Any]:
        prev_bundle = self._prev_bundle(scope)
        public = apply_rest_reconcile_ingest(
            scope=scope,
            prev_bundle=prev_bundle,
            reconcile=reconcile,
            accounting=accounting,
            ws_position_hint=ws_position_hint,
            ws_execution_hint=ws_execution_hint,
            normalized=normalized,
            snapshot_timestamp=snapshot_timestamp,
            observation_timestamp=observation_timestamp,
            receive_timestamp=receive_timestamp,
            max_ws_age_sec=max_ws_age_sec,
        )
        self._maybe_persist_confirmed(scope, public, prev_bundle=prev_bundle)
        self._emit_observability(scope, public, previous=prev_bundle, incoming=reconcile)
        return public

    def ingest_positions_read_result(
        self,
        *,
        scope: EvidenceScope,
        result: PositionsReadResult,
        **kwargs: Any,
    ) -> dict[str, Any]:
        if result.symbol.strip().upper() != scope.normalized_symbol():
            raise ValueError("positions_read_symbol_mismatch")
        reconcile = reconcile_dict_from_positions_read(result)
        return self.ingest_rest_reconcile(scope=scope, reconcile=reconcile, **kwargs)

    def read_bundle(self, scope: EvidenceScope) -> dict[str, Any] | None:
        entry = self._store.get(scope.store_key())
        if not entry:
            return None
        bundle = entry.get("bundle")
        if not isinstance(bundle, dict):
            return None
        return dict(bundle)

    def read_snapshot(self, scope: EvidenceScope) -> PositionAuthoritySnapshot | None:
        bundle = self.read_bundle(scope)
        if bundle is None:
            return None
        return PositionAuthoritySnapshot(scope=scope, bundle=bundle)

    def _maybe_persist_confirmed(
        self,
        scope: EvidenceScope,
        public_bundle: dict[str, Any],
        *,
        prev_bundle: dict[str, Any] | None,
    ) -> None:
        """Mirror legacy: only successful REST ingest mutates the confirmed store."""
        if str(public_bundle.get("freshness") or "") == "fresh" and public_bundle.get("reason") is None:
            internal = dict(public_bundle)
            self._store[scope.store_key()] = {"bundle": internal, "ts": time.time()}

    def _emit_observability(
        self,
        scope: EvidenceScope,
        public_bundle: dict[str, Any],
        *,
        previous: dict[str, Any] | None,
        incoming: Any,
    ) -> None:
        key = scope.store_key()
        log_decision(
            ComponentId.POSITION_AUTHORITY,
            event_name="position_authority_rest_ingest",
            message="REST position evidence evaluated",
            decision=str(public_bundle.get("long_state") or "unknown"),
            inputs={
                "scope_key": key,
                "symbol": scope.normalized_symbol(),
                "trade_generation": scope.trade_generation,
                "had_previous": previous is not None,
                "incoming_ok": bool((incoming or {}).get("ok")) if isinstance(incoming, dict) else False,
            },
            result={
                "long_state": public_bundle.get("long_state"),
                "short_state": public_bundle.get("short_state"),
                "freshness": public_bundle.get("freshness"),
                "reason": public_bundle.get("reason"),
            },
        )