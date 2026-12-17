"""Per-symbol LIVE setup reset epoch + preserved operator preferences (post RESET)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .hlm_hedge_schema_v1 import HlmHedgeValidationError


def resolve_setup_reset_state_dir() -> Path:
    ud = Path(__file__).resolve().parent / "user_data"
    raw = os.environ.get("HLM_LIVE_SETUP_RESET_STATE_DIR", "").strip()
    if raw:
        return Path(raw)
    return ud / "hlm_live_setup_reset_state_v1"


def _state_path(symbol: str, live_setup_id: str) -> Path:
    sym = symbol.upper()
    sid = str(live_setup_id or "").replace("/", "_")
    return resolve_setup_reset_state_dir() / f"{sym}_{sid}_setup_reset_state.json"


def record_setup_reset_state(
    symbol: str,
    live_setup_id: str,
    *,
    setup_reset_epoch: str,
    preserved_preferences: dict[str, Any] | None = None,
    reset_complete: bool = True,
) -> dict[str, Any]:
    doc = {
        "symbol": symbol.upper(),
        "live_setup_id": live_setup_id,
        "setup_reset_epoch": str(setup_reset_epoch),
        "preserved_preferences": dict(preserved_preferences or {}),
        "reset_complete": bool(reset_complete),
    }
    path = _state_path(symbol, live_setup_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return doc


def load_setup_reset_state(symbol: str, live_setup_id: str) -> dict[str, Any] | None:
    path = _state_path(symbol, live_setup_id)
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return raw if isinstance(raw, dict) else None


def live_setup_reset_authority_payload(symbol: str, live_setup_id: str) -> dict[str, Any]:
    sym = symbol.upper()
    sid = str(live_setup_id or "").strip()
    st = load_setup_reset_state(sym, sid) if sid else None
    epoch = str((st or {}).get("setup_reset_epoch") or "").strip() or None
    if st is None or not epoch:
        return {
            "symbol": sym,
            "live_setup_id": sid,
            "setup_reset_epoch": None,
            "reset_complete": False,
        }
    complete = bool(st.get("reset_complete", True))
    return {
        "symbol": sym,
        "live_setup_id": sid,
        "setup_reset_epoch": epoch,
        "reset_complete": complete,
    }


def attach_live_setup_reset_authority(
    status: dict[str, Any],
    *,
    symbol: str,
    hedge_setup_id: str | None,
) -> None:
    if not symbol or not hedge_setup_id:
        return
    from .hlm_live_store_v1 import live_setup_id_from_hedge

    sid = live_setup_id_from_hedge(hedge_setup_id)
    if not sid:
        return
    status["live_setup_reset_authority"] = live_setup_reset_authority_payload(symbol, sid)


def prepared_local_reset_epoch_guard_active(symbol: str, live_setup_id: str) -> bool:
    """True when live prepared-local mutations must match durable RESET epoch."""
    from .hlm_live_real_store_v1 import load_real_session
    from .hlm_live_pending_entry_v1 import pending_entry_session_active

    sym = symbol.upper()
    sid = str(live_setup_id or "").strip()
    if not sid:
        return False
    real_sess = load_real_session(sym, sid)
    if real_sess and (
        bool(real_sess.get("real_session_active"))
        or pending_entry_session_active(real_sess)
    ):
        return False
    st = load_setup_reset_state(sym, sid)
    if not st or not str(st.get("setup_reset_epoch") or "").strip():
        return False
    return True


def assert_live_setup_reset_epoch(body: dict[str, Any], *, symbol: str, live_setup_id: str) -> None:
    """Reject live prepared-local requests stamped with a superseded RESET."""
    st = load_setup_reset_state(symbol, live_setup_id)
    if not st or not str(st.get("setup_reset_epoch") or "").strip():
        return
    if not bool(st.get("reset_complete", True)):
        raise HlmHedgeValidationError("setup_reset_in_progress")
    server_epoch = str(st["setup_reset_epoch"]).strip()
    client_epoch = str(body.get("setup_reset_epoch") or "").strip()
    if client_epoch and client_epoch != server_epoch:
        raise HlmHedgeValidationError("stale setup_reset_epoch")


def assert_chart_assign_reset_epoch(body: dict[str, Any], *, symbol: str, live_setup_id: str) -> None:
    assert_live_setup_reset_epoch(body, symbol=symbol, live_setup_id=live_setup_id)


def assert_preview_drag_reset_epoch(body: dict[str, Any], *, symbol: str, live_setup_id: str) -> None:
    """Server-side RESET epoch guard for preview/drag (prepared-local setups)."""
    if prepared_local_reset_epoch_guard_active(symbol, live_setup_id):
        assert_live_setup_reset_epoch(body, symbol=symbol, live_setup_id=live_setup_id)


def prepare_body_for_chart_assign_bootstrap(
    body: dict[str, Any],
    *,
    symbol: str,
    live_setup_id: str,
) -> dict[str, Any]:
    """Build a live_prepare body from chart-assign request + last RESET preserved prefs."""
    st = load_setup_reset_state(symbol, live_setup_id) or {}
    preserved = dict(st.get("preserved_preferences") or {})
    sym = symbol.upper()
    prep: dict[str, Any] = {"symbol": sym}
    qty = body.get("planned_long_qty") or preserved.get("planned_long_qty")
    if qty not in (None, ""):
        prep["planned_long_qty"] = str(qty).strip()
    entry_type = body.get("entry_type") or preserved.get("entry_type") or "Market"
    prep["entry_type"] = str(entry_type).strip()
    if body.get("limit_price") not in (None, ""):
        prep["limit_price"] = body.get("limit_price")
    elif preserved.get("limit_price") not in (None, ""):
        prep["limit_price"] = preserved.get("limit_price")
    off = body.get("close_rest_offset_pct") or preserved.get("close_rest_offset_pct")
    if off not in (None, ""):
        prep["close_rest_offset_pct"] = str(off).strip()
    if body.get("primary_side") not in (None, ""):
        prep["primary_side"] = body.get("primary_side")
    if not prep.get("planned_long_qty"):
        from .hlm_manual_sim_lab_v1 import load_bundle
        from .hlm_setup_registry_v1 import setup_id_for_symbol

        hedge = setup_id_for_symbol(sym) or str(live_setup_id).replace("-live", "")
        bundle = load_bundle(symbol=sym, hedge_setup_id=hedge)
        bundle_qty = None
        if bundle is not None:
            pe = bundle.pending_entry if isinstance(bundle.pending_entry, dict) else None
            if pe and pe.get("planned_long_qty") not in (None, ""):
                bundle_qty = pe.get("planned_long_qty")
        prep["planned_long_qty"] = str(bundle_qty or "400").strip()
    if not prep.get("close_rest_offset_pct"):
        prep["close_rest_offset_pct"] = str(preserved.get("close_rest_offset_pct") or "0.3").strip()
    prep.setdefault("entry_type", "Market")
    return prep


def stamp_setup_reset_epoch_on_preview(
    preview: dict[str, Any],
    *,
    symbol: str,
    live_setup_id: str,
) -> None:
    """Attach durable RESET epoch to preview docs for client/server lifecycle guards."""
    sym = symbol.upper()
    sid = str(live_setup_id or "").strip()
    if not sid:
        return
    st = load_setup_reset_state(sym, sid)
    epoch = str((st or {}).get("setup_reset_epoch") or "").strip()
    if epoch:
        preview["setup_reset_epoch"] = epoch


def enrich_live_prepare_body_from_reset_preserves(
    body: dict[str, Any],
    *,
    symbol: str,
    live_setup_id: str,
) -> dict[str, Any]:
    """Seed missing trading-box scalars from last RESET preserved_preferences (same path as chart assign)."""
    st = load_setup_reset_state(symbol, live_setup_id) or {}
    preserved = dict(st.get("preserved_preferences") or {})
    out = dict(body)
    for key in ("planned_long_qty", "close_rest_offset_pct", "entry_type", "limit_price"):
        if out.get(key) in (None, "") and preserved.get(key) not in (None, ""):
            out[key] = preserved[key]
    return out