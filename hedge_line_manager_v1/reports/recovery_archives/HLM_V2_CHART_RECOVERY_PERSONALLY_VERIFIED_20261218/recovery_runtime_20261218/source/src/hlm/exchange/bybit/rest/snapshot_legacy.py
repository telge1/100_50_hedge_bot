"""Legacy bundle dict mapping for composed snapshots."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .models import ComposedExchangeSnapshot, SectionPresence, SnapshotSection


def consumer_safe_bundle_read_error(
    snap: ComposedExchangeSnapshot,
    *,
    existing: str | None = None,
) -> str | None:
    """
    Fail-closed readiness mapping — failed/incomplete sections must not look like empty books.

    Used by authoritative V2 bundle cutover only; does not change legacy OFF bundle assembly.
    """
    if existing:
        return existing
    if snap.plan_error:
        return snap.plan_error
    if not snap.required_data_complete:
        return "required_sections_incomplete"
    pos_presence = snap.section_presence(SnapshotSection.POSITIONS)
    if SnapshotSection.POSITIONS in snap.request.requested_sections and pos_presence not in (
        SectionPresence.SUCCESS,
        SectionPresence.EMPTY_CONFIRMED,
    ):
        msg = snap.positions.message if snap.positions else None
        return (msg or f"positions_{pos_presence.value}")[:200]
    if SnapshotSection.OPEN_ORDERS in snap.request.requested_sections:
        oo_presence = snap.section_presence(SnapshotSection.OPEN_ORDERS)
        if oo_presence not in (SectionPresence.SUCCESS, SectionPresence.EMPTY_CONFIRMED):
            msg = snap.open_orders.message if snap.open_orders else None
            return (msg or f"open_orders_{oo_presence.value}")[:200]
    if snap.incomplete_sections or snap.failed_sections:
        return "section_read_failed"
    return None


def composed_snapshot_to_legacy_bundle_dict(
    snap: ComposedExchangeSnapshot,
    *,
    authoritative: bool = True,
) -> dict[str, Any]:
    """Map to ``hlm_live_exchange_bundle_v1.fetch_exchange_bundle``-shaped dict."""
    sym = snap.symbol
    read_error: str | None = snap.plan_error
    if authoritative:
        read_error = consumer_safe_bundle_read_error(snap, existing=read_error)
    elif not snap.required_data_complete:
        read_error = read_error or "required_sections_incomplete"

    if not authoritative and snap.failed_sections and read_error is None:
        read_error = "section_read_failed"

    v2_ok = authoritative and snap.required_data_complete and read_error is None

    return {
        "symbol": sym,
        "positions": _legacy_positions(snap),
        "open_orders": _legacy_open_orders(snap, authoritative=authoritative),
        "wallet": _legacy_wallet(snap, authoritative=authoritative),
        "instrument_meta": _legacy_instrument_meta(snap),
        "reference_price": _legacy_reference_price(snap),
        "read_error": read_error,
        "cache_eligible": False,
        "v2_authoritative": v2_ok,
        "bundle_section_presence": {
            s.value: snap.section_presence(s).value
            for s in snap.request.requested_sections
        },
    }


def _legacy_instrument_meta(snap: ComposedExchangeSnapshot) -> dict[str, Any] | None:
    if snap.instrument is None:
        return None
    if snap.instrument.ok and snap.instrument.meta is not None:
        return snap.instrument.meta.to_legacy_dict()
    return None


def _legacy_reference_price(snap: ComposedExchangeSnapshot) -> Decimal | None:
    if snap.reference_price is None:
        return None
    if snap.reference_price.ok:
        return snap.reference_price.price
    return None


def _legacy_positions(snap: ComposedExchangeSnapshot) -> dict[str, Any] | None:
    if snap.positions is None:
        return None
    return snap.positions.to_legacy_positions_dict()


def _legacy_open_orders(snap: ComposedExchangeSnapshot, *, authoritative: bool) -> dict[str, Any] | None:
    if snap.open_orders is None:
        return None
    presence = snap.section_presence(SnapshotSection.OPEN_ORDERS)
    if authoritative and presence not in (SectionPresence.SUCCESS, SectionPresence.EMPTY_CONFIRMED):
        return {
            "ok": False,
            "symbol": snap.symbol,
            "orders": [],
            "order_writes_disabled": True,
            "reason": snap.open_orders.message or presence.value,
        }
    return snap.open_orders.to_legacy_dict()


def _legacy_wallet(snap: ComposedExchangeSnapshot, *, authoritative: bool) -> dict[str, Any] | None:
    if snap.wallet is None:
        return None
    presence = snap.section_presence(SnapshotSection.WALLET)
    if authoritative and presence != SectionPresence.SUCCESS:
        return snap.wallet.to_legacy_dict()
    return snap.wallet.to_legacy_dict()