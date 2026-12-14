"""Central position authority port — delegates to canonical confirmed store."""

from __future__ import annotations

from typing import Any

from hlm.exchange.bybit.rest.models import PositionsReadResult

from .confirmed_runtime import ingest_rest_reconcile
from .confirmed_store import confirmed_store_get_bundle
from .models import EvidenceScope, PositionAuthoritySnapshot
from .v2_evidence import reconcile_dict_from_positions_read


class CentralPositionAuthority:
    """V2 runtime view over the single canonical confirmed position store."""

    def clear(self) -> None:
        from .confirmed_runtime import clear_position_authority_store

        clear_position_authority_store()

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
        return ingest_rest_reconcile(
            symbol=scope.normalized_symbol(),
            live_setup_id=scope.live_setup_id,
            trade_generation=scope.trade_generation,
            reconcile=reconcile,
            accounting=accounting,
            ws_position_hint=ws_position_hint,
            ws_execution_hint=ws_execution_hint,
            normalized=normalized,
            snapshot_timestamp=snapshot_timestamp,
            observation_timestamp=observation_timestamp,
            receive_timestamp=receive_timestamp,
            max_ws_age_sec=max_ws_age_sec,
            account_scope=scope.account_scope,
        )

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
        return confirmed_store_get_bundle(scope.store_key())

    def read_snapshot(self, scope: EvidenceScope) -> PositionAuthoritySnapshot | None:
        bundle = self.read_bundle(scope)
        if bundle is None:
            return None
        return PositionAuthoritySnapshot(scope=scope, bundle=bundle)