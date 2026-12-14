"""Canonical position authority runtime API (legacy-compatible signatures)."""

from __future__ import annotations

import time
from typing import Any

from hlm.observability import ComponentId, log_decision

from .confirmed_store import (
    confirmed_store_clear,
    confirmed_store_get_bundle,
    confirmed_store_set_bundle,
)
from .hint_apply import build_position_hints_bundle
from .models import EvidenceScope
from .position_trace_port import emit_position_authority_trace
from .rest_apply import apply_rest_reconcile_ingest, bundle_to_public


def _scope_for_legacy(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    account_scope: str = "default",
) -> EvidenceScope:
    return EvidenceScope(
        symbol=symbol,
        live_setup_id=live_setup_id,
        trade_generation=trade_generation,
        account_scope=account_scope,
    )


def _emit_observability(
    scope: EvidenceScope,
    public_bundle: dict[str, Any],
    *,
    previous: dict[str, Any] | None,
    incoming: Any,
    event_name: str = "position_authority_rest_ingest",
) -> None:
    log_decision(
        ComponentId.POSITION_AUTHORITY,
        event_name=event_name,
        message="Position evidence evaluated",
        decision=str(public_bundle.get("long_state") or "unknown"),
        inputs={
            "scope_key": scope.store_key(),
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


def ingest_rest_reconcile(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    reconcile: dict[str, Any] | None,
    accounting: dict[str, Any] | None = None,
    ws_position_hint: dict[str, Any] | None = None,
    ws_execution_hint: dict[str, Any] | None = None,
    normalized: dict[str, Any] | None = None,
    snapshot_timestamp: float | None = None,
    observation_timestamp: float | None = None,
    receive_timestamp: float | None = None,
    max_ws_age_sec: float = 30.0,
    account_scope: str = "default",
) -> dict[str, Any]:
    scope = _scope_for_legacy(
        symbol=symbol,
        live_setup_id=live_setup_id,
        trade_generation=trade_generation,
        account_scope=account_scope,
    )
    key = scope.store_key()
    prev_bundle = confirmed_store_get_bundle(key)
    now = time.time()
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
        now=now,
    )
    if str(public.get("freshness") or "") == "fresh" and public.get("reason") is None:
        publish_body = dict(public)
        confirmed_store_set_bundle(key, publish_body, ts=now)
        public = bundle_to_public(publish_body)
    emit_position_authority_trace(bundle=public, previous=prev_bundle, incoming=reconcile)
    _emit_observability(scope, public, previous=prev_bundle, incoming=reconcile)
    return public


def ingest_position_hints(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    accounting: dict[str, Any] | None = None,
    ws_position_hint: dict[str, Any] | None = None,
    ws_execution_hint: dict[str, Any] | None = None,
    max_ws_age_sec: float = 30.0,
    account_scope: str = "default",
) -> dict[str, Any]:
    scope = _scope_for_legacy(
        symbol=symbol,
        live_setup_id=live_setup_id,
        trade_generation=trade_generation,
        account_scope=account_scope,
    )
    key = scope.store_key()
    prev_bundle = confirmed_store_get_bundle(key)
    now = time.time()
    internal = build_position_hints_bundle(
        scope=scope,
        prev_bundle=prev_bundle,
        accounting=accounting,
        ws_position_hint=ws_position_hint,
        ws_execution_hint=ws_execution_hint,
        max_ws_age_sec=max_ws_age_sec,
        now=now,
    )
    publish_body = dict(internal)
    confirmed_store_set_bundle(key, publish_body, ts=now)
    public = bundle_to_public(publish_body)
    emit_position_authority_trace(bundle=public, previous=prev_bundle, incoming={"hints": True})
    _emit_observability(
        scope,
        public,
        previous=prev_bundle,
        incoming={"hints": True},
        event_name="position_authority_hint_ingest",
    )
    return public


def read_position_authority_bundle(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    account_scope: str = "default",
) -> dict[str, Any] | None:
    scope = _scope_for_legacy(
        symbol=symbol,
        live_setup_id=live_setup_id,
        trade_generation=trade_generation,
        account_scope=account_scope,
    )
    bundle = confirmed_store_get_bundle(scope.store_key())
    if bundle is None:
        return None
    return bundle_to_public(bundle)


def clear_position_authority_store() -> None:
    confirmed_store_clear()