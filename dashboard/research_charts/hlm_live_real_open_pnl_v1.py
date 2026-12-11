"""Read-only REAL open-position P&L for HLM status (leg unrealised only)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_position_authority_v1 import (
    CONFIRMED_ACTIVE,
    CONFIRMED_FLAT,
    CONFLICTING,
    READ_FAILED,
    STALE,
    UNKNOWN,
)
from .hlm_position_model_v1 import compute_unrealised_long_pnl, compute_unrealised_short_pnl


def _dec(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        d = Decimal(str(val))
    except Exception:
        return None
    if not d.is_finite():
        return None
    return d


def _fmt_pnl(val: Decimal | None) -> str | None:
    if val is None:
        return None
    return format(val.quantize(Decimal("0.000001")), "f")


def _authority_usable(*, session: dict[str, Any], authority: dict[str, Any], symbol: str) -> bool:
    sym = str(symbol or "").upper()
    if str(authority.get("symbol") or "").upper() not in ("", sym):
        return False
    sess_sid = str(session.get("live_setup_id") or "")
    auth_sid = str(authority.get("live_setup_id") or "")
    if sess_sid and auth_sid and sess_sid != auth_sid:
        return False
    sess_gen = session.get("trade_generation")
    auth_gen = authority.get("trade_generation")
    if sess_gen is None or auth_gen is None:
        return False
    return str(sess_gen) == str(auth_gen)


def _rest_qty_matches(
    *,
    authority: dict[str, Any],
    leg: str,
    current_qty: Decimal | None,
) -> bool:
    if current_qty is None:
        return False
    key = "observed_rest_long_qty" if leg == "long" else "observed_rest_short_qty"
    rest_qty = _dec(authority.get(key))
    if rest_qty is None:
        return False
    return rest_qty == current_qty


def _leg_open_pnl(
    *,
    leg: str,
    authority: dict[str, Any],
    session: dict[str, Any],
    entry_fill_price: str | None,
) -> Decimal | None:
    state_key = "long_state" if leg == "long" else "short_state"
    state = str(authority.get(state_key) or UNKNOWN)
    if state in (UNKNOWN, STALE, READ_FAILED, CONFLICTING):
        return None
    if state == CONFIRMED_FLAT:
        return Decimal("0")

    qty_key = "current_long_qty" if leg == "long" else "current_short_qty"
    avg_key = "long_avg_price" if leg == "long" else "short_avg_price"
    upnl_key = "long_unrealised_pnl" if leg == "long" else "short_unrealised_pnl"

    qty = _dec(authority.get(qty_key))
    if qty is None:
        return None
    if qty <= 0:
        if state == CONFIRMED_ACTIVE:
            return None
        return Decimal("0")

    avg = _dec(authority.get(avg_key))
    if avg is None and entry_fill_price not in (None, ""):
        avg = _dec(entry_fill_price)
    mark = _dec(authority.get("mark_price"))
    exchange_upnl = _dec(authority.get(upnl_key))

    if (
        exchange_upnl is not None
        and str(authority.get("source") or "") == "rest_position_snapshot"
        and _rest_qty_matches(authority=authority, leg=leg, current_qty=qty)
    ):
        return exchange_upnl

    if qty is not None and avg is not None and mark is not None:
        if leg == "long":
            return compute_unrealised_long_pnl(size=qty, avg_price=avg, mark_price=mark)
        return compute_unrealised_short_pnl(size=qty, avg_price=avg, mark_price=mark)

    if exchange_upnl is not None and _rest_qty_matches(authority=authority, leg=leg, current_qty=qty):
        return exchange_upnl
    return None


def enrich_real_open_pnl_status_fields(
    base: dict[str, Any],
    *,
    symbol: str,
    session: dict[str, Any],
) -> dict[str, Any]:
    """Project leg unrealised P&L into status.pnl (no network, no accounting changes)."""
    out = dict(base)
    authority = session.get("position_authority")
    if not isinstance(authority, dict) or not _authority_usable(session=session, authority=authority, symbol=symbol):
        from .hlm_live_real_projection_v1 import resolve_session_position_authority

        authority = resolve_session_position_authority(session, symbol=symbol)
        if authority:
            session["position_authority"] = authority
    if not isinstance(authority, dict) or not _authority_usable(session=session, authority=authority, symbol=symbol):
        return out

    from .hlm_live_entry_fill_authority_v1 import (
        authoritative_long_entry_fill_price,
        authoritative_short_entry_fill_price,
    )

    long_fill = authoritative_long_entry_fill_price(session)
    short_fill = authoritative_short_entry_fill_price(session)

    long_pnl = _leg_open_pnl(
        leg="long",
        authority=authority,
        session=session,
        entry_fill_price=long_fill,
    )
    short_pnl = _leg_open_pnl(
        leg="short",
        authority=authority,
        session=session,
        entry_fill_price=short_fill,
    )

    pnl = dict(out.get("pnl") or {})
    pnl["long_pnl"] = _fmt_pnl(long_pnl)
    pnl["short_pnl"] = _fmt_pnl(short_pnl)
    if long_pnl is not None and short_pnl is not None:
        pnl["combined_open_pnl"] = _fmt_pnl(long_pnl + short_pnl)
    out["pnl"] = pnl

    mark = _dec(authority.get("mark_price"))
    if mark is not None and mark > 0:
        pos = dict(out.get("position") or {})
        pos["mark_price"] = format(mark, "f")
        out["position"] = pos
    return out