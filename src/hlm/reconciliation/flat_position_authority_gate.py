"""Flat/clean-start position authority preflight ingest (generation-scoped)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from hlm.positions.confirmed_runtime import read_position_authority_bundle

from .position_authority_integration import (
    apply_authoritative_position_authority_to_session,
    update_position_authority_from_reconcile,
)


def _session_trade_generation(session: dict[str, Any]) -> int:
    try:
        return int(session.get("trade_generation") or 0)
    except (TypeError, ValueError):
        return 0


def _position_authority_generation_aligned(session: dict[str, Any], pa: dict[str, Any] | None) -> bool:
    if not pa:
        return False
    pa_gen = pa.get("trade_generation")
    if pa_gen is None:
        return False
    try:
        pa_gen = int(pa_gen)
    except (TypeError, ValueError):
        return False
    return pa_gen == _session_trade_generation(session)


def resolve_position_authority_for_session(
    session: dict[str, Any],
    *,
    symbol: str,
    live_setup_id: str,
) -> dict[str, Any] | None:
    pa = session.get("position_authority")
    if isinstance(pa, dict) and pa and _position_authority_generation_aligned(session, pa):
        return pa
    return read_position_authority_bundle(
        symbol=symbol,
        live_setup_id=live_setup_id,
        trade_generation=session.get("trade_generation"),
    )


def positions_bundle_from_exchange_quantities(
    *,
    symbol: str,
    long_qty: Decimal,
    short_qty: Decimal,
    ok: bool = True,
) -> dict[str, Any]:
    sym = symbol.upper()
    if not ok:
        return {"ok": False, "symbol": sym, "long": [], "short": []}
    return {
        "ok": True,
        "symbol": sym,
        "long": [{"symbol": sym, "size": format(long_qty, "f"), "side": "Buy"}] if long_qty > 0 else [],
        "short": [{"symbol": sym, "size": format(short_qty, "f"), "side": "Sell"}] if short_qty > 0 else [],
    }


def ingest_position_authority_from_bundles(
    session: dict[str, Any],
    *,
    symbol: str,
    live_setup_id: str,
    positions_bundle: dict[str, Any] | None,
    worker_accounting: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not positions_bundle or not positions_bundle.get("ok"):
        return resolve_position_authority_for_session(session, symbol=symbol, live_setup_id=live_setup_id)
    reconcile = {
        "ok": bool(positions_bundle.get("ok")),
        "positions": {
            "long": list(positions_bundle.get("long") or []),
            "short": list(positions_bundle.get("short") or []),
        },
        "positions_read": {"ok": True, "transport_status": "ok", "data_validity": "valid"},
    }
    _norm, bundle = update_position_authority_from_reconcile(
        symbol=symbol,
        live_setup_id=live_setup_id,
        trade_generation=session.get("trade_generation"),
        reconcile=reconcile,
        accounting=worker_accounting,
    )
    apply_authoritative_position_authority_to_session(
        session, bundle, accounting=worker_accounting
    )
    return bundle


def reconcile_position_authority_for_clean_start_gate(
    session: dict[str, Any],
    *,
    symbol: str,
    live_setup_id: str,
    long_qty: Decimal,
    short_qty: Decimal,
    worker_accounting: dict[str, Any] | None = None,
    positions_read_ok: bool = True,
) -> dict[str, Any] | None:
    bundle = positions_bundle_from_exchange_quantities(
        symbol=symbol,
        long_qty=long_qty,
        short_qty=short_qty,
        ok=positions_read_ok,
    )
    if not bundle.get("ok"):
        return resolve_position_authority_for_session(session, symbol=symbol, live_setup_id=live_setup_id)
    return ingest_position_authority_from_bundles(
        session,
        symbol=symbol,
        live_setup_id=live_setup_id,
        positions_bundle=bundle,
        worker_accounting=worker_accounting,
    )


__all__ = [
    "ingest_position_authority_from_bundles",
    "positions_bundle_from_exchange_quantities",
    "reconcile_position_authority_for_clean_start_gate",
    "resolve_position_authority_for_session",
]