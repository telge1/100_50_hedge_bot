"""P1C — SIM chart action lines ↔ LIVE preview consistency (no exchange writes)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_instrument_precision_v1 import round_trade_price
from .hlm_live_store_v1 import _utc
from .hlm_live_transfer_v1 import collect_sim_hlines

SYNC_STALE = "STALE"
SYNC_SYNCED = "SYNCED"


def _line_key(row: dict[str, Any]) -> str:
    return str(row.get("hedge_action") or "")


def _exchange_px(symbol: str, price: float | Decimal | str | None) -> str | None:
    if price is None:
        return None
    try:
        return format(round_trade_price(symbol.upper(), Decimal(str(price))), "f")
    except Exception:
        return None


def sim_action_line_fingerprint(session: Any, symbol: str) -> list[dict[str, Any]]:
    """Current hedge hlines from chart (SIM owner), exchange-rounded prices."""
    sym = symbol.upper()
    rows = collect_sim_hlines(session, sym)
    out: list[dict[str, Any]] = []
    for row in rows:
        px = _exchange_px(sym, row.get("price"))
        out.append(
            {
                "hedge_action": _line_key(row),
                "sim_drawing_id": str(row.get("sim_drawing_id") or ""),
                "trigger_price_exchange": px,
                "trigger_direction": str(row.get("trigger_direction") or ""),
            }
        )
    out.sort(key=lambda r: (r["hedge_action"], r["sim_drawing_id"]))
    return out


def preview_action_line_fingerprint(preview: dict[str, Any]) -> list[dict[str, Any]]:
    sym = str(preview.get("symbol") or "").upper()
    out: list[dict[str, Any]] = []
    for line in preview.get("action_lines") or []:
        raw = line.get("trigger_price_exchange") or line.get("trigger_price_raw")
        px = _exchange_px(sym, raw) if raw is not None else None
        out.append(
            {
                "hedge_action": _line_key(line),
                "sim_drawing_id": str(line.get("sim_drawing_id") or ""),
                "trigger_price_exchange": px,
                "trigger_direction": str(line.get("trigger_direction") or ""),
            }
        )
    out.sort(key=lambda r: (r["hedge_action"], r["sim_drawing_id"]))
    return out


def assess_preview_sync(session: Any, preview: dict[str, Any], *, symbol: str) -> dict[str, Any]:
    """Compare preview action_lines to current SIM hedge hlines."""
    sym = symbol.upper()
    sim_lines = sim_action_line_fingerprint(session, sym)
    prev_lines = preview_action_line_fingerprint(preview)
    reasons: list[str] = []
    sim_by_id = {r["sim_drawing_id"]: r for r in sim_lines if r["sim_drawing_id"]}
    sim_by_action: dict[str, list[dict[str, Any]]] = {}
    for r in sim_lines:
        sim_by_action.setdefault(r["hedge_action"], []).append(r)

    prev_ids = {r["sim_drawing_id"] for r in prev_lines if r["sim_drawing_id"]}
    sim_ids = {r["sim_drawing_id"] for r in sim_lines if r["sim_drawing_id"]}
    missing_on_chart = sorted(prev_ids - sim_ids)
    if missing_on_chart:
        reasons.append("sim_drawing_id_absent_on_chart")
    new_on_chart_only = sorted(sim_ids - prev_ids)
    if new_on_chart_only and prev_lines:
        reasons.append("sim_drawing_id_replaced_or_added")

    if len(sim_lines) != len(prev_lines):
        reasons.append("action_line_count_mismatch")

    for pl in prev_lines:
        sid = pl["sim_drawing_id"]
        if sid and sid not in sim_by_id:
            continue
        if sid:
            sl = sim_by_id[sid]
            if pl["trigger_price_exchange"] != sl["trigger_price_exchange"]:
                reasons.append(f"trigger_price_mismatch:{pl['hedge_action']}")
        else:
            reasons.append("missing_sim_drawing_id")

    # Match by hedge_action when ids drifted but one line each
    if not prev_lines and sim_lines:
        reasons.append("preview_has_no_action_lines")
    elif prev_lines and not sim_lines:
        reasons.append("chart_has_no_hedge_action_lines")

    status = SYNC_SYNCED if not reasons else SYNC_STALE
    return {
        "status": status,
        "reasons": reasons,
        "checked_at": _utc(),
        "sim_fingerprint": sim_lines,
        "preview_fingerprint": prev_lines,
        "missing_sim_drawing_ids": missing_on_chart,
        "chart_only_sim_drawing_ids": new_on_chart_only,
    }


def apply_sync_state(preview: dict[str, Any], assessment: dict[str, Any]) -> None:
    preview["sync_state"] = {
        "status": assessment.get("status"),
        "reasons": list(assessment.get("reasons") or []),
        "checked_at": assessment.get("checked_at"),
        "missing_sim_drawing_ids": list(assessment.get("missing_sim_drawing_ids") or []),
    }


def sync_blockers_from_preview(preview: dict[str, Any]) -> list[str]:
    st = (preview.get("sync_state") or {}).get("status")
    if st == SYNC_STALE:
        return ["PREVIEW_SIM_SYNC_STALE"]
    if st not in (SYNC_SYNCED, None):
        return ["PREVIEW_SIM_SYNC_UNKNOWN"]
    if st is None and preview.get("action_lines"):
        return ["PREVIEW_SIM_SYNC_UNCHECKED"]
    return []


def sync_chart_hedge_hline_price(session: Any, *, drawing_id: str, symbol: str, price_exchange: Decimal) -> dict[str, Any]:
    """Persist SIM hedge hline price after unified preview/chart drag (P1D)."""
    sym = symbol.upper()
    if drawing_id not in session.drawings:
        return {"ok": False, "error": "drawing_not_found"}
    d = session.drawings.get_drawing(drawing_id)
    if str(d.symbol or "").upper() != sym:
        return {"ok": False, "error": "symbol_mismatch"}
    if d.locked:
        return {"ok": False, "error": "drawing_locked"}
    trp = session._trp
    dc_replace = trp["dc_replace"]
    updated = dc_replace(d, price=float(price_exchange))
    session.drawings.update_drawing(updated)
    session.persist_drawings()
    return {
        "ok": True,
        "drawing_id": drawing_id,
        "price_exchange": format(price_exchange, "f"),
        "price_raw": float(price_exchange),
    }


def rebuild_body_from_exchange_ref(preview: dict[str, Any]) -> dict[str, Any]:
    """Body for rebuild_order_preparation using last exchange snapshot."""
    readiness = preview.get("readiness") or {}
    ref = preview.get("exchange_snapshot_ref") or {}
    body: dict[str, Any] = {"readiness_variant": readiness.get("variant") or ref.get("variant") or "A"}
    if ref.get("long_qty") is not None or ref.get("data_source"):
        body["exchange_snapshot"] = {**ref, "data_source": ref.get("data_source") or "EXCHANGE"}
    return body