"""Release stale HLM_REAL hedge drawing bindings back to HLM_SIM (prepared mode)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from .hlm_drawing_ownership_v1 import HLM_SIM_OWNER
from .hlm_hedge_schema_v1 import EXECUTION_STATUS_DRAFT, is_hedge_hline_metadata
from .hlm_live_pending_entry_v1 import pending_entry_session_active
from .hlm_live_real_session_v1 import real_session_active

HLM_REAL_OWNER = "HLM_REAL"

REAL_EXCHANGE_META_KEYS = (
    "hlm_exchange_order_id",
    "hlm_exchange_trigger_price",
    "hlm_exchange_order_link_id",
)


def _norm_oid(val: Any) -> str:
    return str(val or "").strip()


def _drawing_meta(drawing: Any) -> dict[str, Any]:
    if drawing is None:
        return {}
    return dict(getattr(drawing, "metadata", None) or {})


def _confirmed_price_for_drawing(drawing: Any, meta: dict[str, Any], preview_line: dict[str, Any] | None) -> Decimal | None:
    for raw in (
        meta.get("hlm_exchange_trigger_price"),
        getattr(drawing, "price", None),
        (preview_line or {}).get("trigger_price_exchange"),
        (preview_line or {}).get("trigger_price_raw"),
    ):
        if raw is None or raw == "":
            continue
        try:
            px = Decimal(str(raw))
        except (InvalidOperation, ValueError):
            continue
        if px > 0:
            return px
    return None


def assess_stale_real_hedge_drawing_release(
    *,
    session: dict[str, Any] | None,
    drawing_meta: dict[str, Any],
    live_line_ref: str | None,
    order_map: dict[str, Any] | None,
    open_orders: list[dict[str, Any]] | None,
    order_terminal: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Fail-closed: only release when REAL session is gone and hedge order is terminal/absent."""
    if str(drawing_meta.get("owner") or "") != HLM_REAL_OWNER:
        return {"ok": False, "blocked": False, "reason": "not_hlm_real_owner", "skippable": True}
    if not is_hedge_hline_metadata(drawing_meta):
        return {"ok": False, "blocked": True, "reason": "not_hedge_hline"}

    sess = session or {}
    sym = str(sess.get("symbol") or "").upper()
    sid = str(sess.get("live_setup_id") or "")
    if sym and sid and real_session_active(sym, sid):
        return {"ok": False, "blocked": True, "reason": "real_session_active"}
    if pending_entry_session_active(sess):
        return {"ok": False, "blocked": True, "reason": "pending_entry_session_active"}
    if sess.get("entry_submit_inflight") or sess.get("entry_amend_inflight"):
        return {"ok": False, "blocked": True, "reason": "entry_operation_inflight"}

    ref = str(live_line_ref or "").strip()
    omap = dict(order_map or sess.get("order_map") or {})
    if ref and ref in omap:
        return {"ok": False, "blocked": True, "reason": "order_map_still_bound", "live_line_ref": ref}

    oid = _norm_oid(drawing_meta.get("hlm_exchange_order_id"))
    link = _norm_oid(drawing_meta.get("hlm_exchange_order_link_id"))
    for row in open_orders or []:
        ro = _norm_oid(row.get("orderId") or row.get("order_id"))
        rl = _norm_oid(row.get("orderLinkId") or row.get("order_link_id"))
        if oid and ro == oid:
            return {"ok": False, "blocked": True, "reason": "exchange_order_still_open", "order_id": oid}
        if link and rl == link:
            return {"ok": False, "blocked": True, "reason": "exchange_order_still_open", "order_link_id": link}

    if order_terminal is not None:
        if not order_terminal.get("ok") and order_terminal.get("reason") in ("no_order_ref",):
            pass
        elif order_terminal.get("terminal_confirmed") is True:
            pass
        elif oid or link:
            if order_terminal.get("terminal_confirmed") is not True:
                return {
                    "ok": False,
                    "blocked": True,
                    "reason": "order_not_terminal_confirmed",
                    "terminal": order_terminal,
                }

    return {"ok": True, "blocked": False, "reason": "safe_to_release", "order_id": oid or None}


def release_hedge_drawing_to_sim_prepared(
    workspace: Any,
    *,
    drawing_id: str,
    symbol: str,
    confirmed_price: Decimal | None = None,
) -> dict[str, Any]:
    """Mutate one drawing: HLM_SIM owner, strip REAL exchange metadata, keep hedge_action + price."""
    did = str(drawing_id or "").strip()
    sym = str(symbol or "").upper()
    if not did:
        return {"ok": False, "reason": "missing_drawing_id"}
    d = workspace.drawings.get_drawing(did)
    if d is None:
        return {"ok": False, "reason": "unknown_drawing_id", "drawing_id": did}
    if str(d.symbol or "").upper() != sym:
        return {"ok": False, "reason": "symbol_mismatch", "drawing_id": did}

    meta = _drawing_meta(d)
    if not is_hedge_hline_metadata(meta):
        return {"ok": False, "reason": "not_hedge_hline", "drawing_id": did}

    px = confirmed_price
    if px is None:
        px = _confirmed_price_for_drawing(d, meta, None)
    new_meta = dict(meta)
    for k in REAL_EXCHANGE_META_KEYS:
        new_meta.pop(k, None)
    new_meta["owner"] = HLM_SIM_OWNER
    new_meta["execution_status"] = EXECUTION_STATUS_DRAFT
    new_meta["armed"] = False

    trp = workspace._trp
    kwargs: dict[str, Any] = {"metadata": new_meta}
    if px is not None:
        kwargs["price"] = float(px)
    updated = trp["dc_replace"](d, **kwargs)
    workspace.drawings.update_drawing(updated)
    workspace.persist_drawings()
    return {
        "ok": True,
        "drawing_id": did,
        "owner": HLM_SIM_OWNER,
        "price": format(px, "f") if px is not None else getattr(updated, "price", None),
    }


def _resolve_order_terminal_readonly(
    executor: Any | None,
    *,
    symbol: str,
    order_id: str | None,
    order_link_id: str | None,
) -> dict[str, Any]:
    if not order_id and not order_link_id:
        return {"ok": True, "terminal_confirmed": True, "reason": "no_order_ref"}
    if executor is None:
        return {"ok": False, "terminal_confirmed": False, "reason": "no_executor_for_terminal_proof"}
    from .hlm_live_flat_position_reconcile_v1 import _readonly_history_order_manager
    from .hlm_live_order_terminal_v1 import resolve_order_terminal

    om = _readonly_history_order_manager(executor)
    return resolve_order_terminal(
        om,
        symbol=symbol,
        order_id=order_id,
        order_link_id=order_link_id,
        timeout=2.5,
        poll_sec=0.2,
    )


def release_stale_real_hedge_drawings_for_preview(
    workspace: Any,
    *,
    symbol: str,
    live_setup_id: str,
    session: dict[str, Any] | None,
    preview: dict[str, Any] | None,
    open_orders: list[dict[str, Any]] | None = None,
    executor: Any | None = None,
    operator: str = "hlm_drawing_ownership_release",
) -> dict[str, Any]:
    """Only preview-linked hedge hlines with HLM_REAL metadata (fail-closed per drawing)."""
    sym = str(symbol or "").upper()
    sid = str(live_setup_id or "")
    lines = list((preview or {}).get("action_lines") or [])
    if not lines:
        return {"ok": True, "released": [], "skipped": "no_action_lines"}

    omap = dict((session or {}).get("order_map") or {})
    released: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    for line in lines:
        if not isinstance(line, dict):
            continue
        did = str(line.get("sim_drawing_id") or "").strip()
        if not did:
            continue
        d = workspace.drawings.get_drawing(did)
        meta = _drawing_meta(d)
        if str(meta.get("owner") or "") != HLM_REAL_OWNER:
            continue
        oid = _norm_oid(meta.get("hlm_exchange_order_id"))
        link = _norm_oid(meta.get("hlm_exchange_order_link_id"))
        terminal = None
        if oid or link:
            terminal = _resolve_order_terminal_readonly(
                executor, symbol=sym, order_id=oid or None, order_link_id=link or None
            )
        elig = assess_stale_real_hedge_drawing_release(
            session=session,
            drawing_meta=meta,
            live_line_ref=str(line.get("live_line_ref") or "") or None,
            order_map=omap,
            open_orders=open_orders,
            order_terminal=terminal,
        )
        if not elig.get("ok"):
            if elig.get("skippable"):
                continue
            blocked.append({"drawing_id": did, **elig})
            continue
        px = _confirmed_price_for_drawing(d, meta, line)
        out = release_hedge_drawing_to_sim_prepared(
            workspace, drawing_id=did, symbol=sym, confirmed_price=px
        )
        if out.get("ok"):
            released.append(out)
        else:
            blocked.append({"drawing_id": did, **out})

    from .hlm_live_real_audit_v1 import append_audit_event

    append_audit_event(
        symbol=sym,
        live_setup_id=sid,
        event_type="hlm_real_drawing_ownership_released",
        payload={
            "operator": operator,
            "released": released,
            "blocked": blocked,
            "actual_exchange_writes": 0,
        },
    )
    return {
        "ok": not blocked,
        "released": released,
        "blocked": blocked,
        "operator": operator,
        "actual_exchange_writes": 0,
    }


def preview_has_stale_real_hedge_drawings(workspace: Any, preview: dict[str, Any] | None) -> bool:
    for line in (preview or {}).get("action_lines") or []:
        if not isinstance(line, dict):
            continue
        did = str(line.get("sim_drawing_id") or "")
        if not did:
            continue
        d = workspace.drawings.get_drawing(did)
        if str(_drawing_meta(d).get("owner") or "") == HLM_REAL_OWNER:
            return True
    return False


def maybe_repair_stale_real_hedge_drawings(
    workspace: Any,
    *,
    symbol: str,
    live_setup_id: str,
    session: dict[str, Any] | None,
    preview: dict[str, Any] | None,
    exchange_snapshot: dict[str, Any] | None,
    open_orders: list[dict[str, Any]] | None = None,
    executor: Any | None = None,
    operator: str = "hlm_stale_real_drawing_repair",
) -> dict[str, Any] | None:
    """Repair path for already-flat sessions (real_session_active false, flat book)."""
    sess = session or {}
    sym = str(symbol or "").upper()
    sid = str(live_setup_id or "")
    if real_session_active(sym, sid):
        return None
    if pending_entry_session_active(sess):
        return None
    if sess.get("entry_submit_inflight") or sess.get("entry_amend_inflight"):
        return None
    if not preview_has_stale_real_hedge_drawings(workspace, preview):
        return None

    snap = exchange_snapshot or {}
    if snap:
        if not snap.get("ok"):
            return {"ok": False, "blocked": True, "reason": "incomplete_exchange_snapshot"}
        long_q = Decimal(str(snap.get("long_qty") or "0"))
        short_q = Decimal(str(snap.get("short_qty") or "0"))
        if long_q > 0 or short_q > 0:
            return {"ok": False, "blocked": True, "reason": "position_not_flat"}
        if int(snap.get("open_orders_total") or 0) > 0 or int(snap.get("entry_open_matches") or 0) > 0:
            return {"ok": False, "blocked": True, "reason": "open_orders_remain"}

    return release_stale_real_hedge_drawings_for_preview(
        workspace,
        symbol=sym,
        live_setup_id=sid,
        session=sess,
        preview=preview,
        open_orders=open_orders,
        executor=executor,
        operator=operator,
    )