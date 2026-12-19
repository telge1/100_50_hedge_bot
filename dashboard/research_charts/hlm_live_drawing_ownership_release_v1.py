"""Release stale HLM_REAL hedge drawing bindings back to HLM_SIM (prepared mode)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from .hlm_drawing_ownership_v1 import HLM_SIM_OWNER
from .hlm_hedge_schema_v1 import EXECUTION_STATUS_DRAFT, is_hedge_hline_metadata
from .hlm_live_pending_entry_v1 import pending_entry_session_active
from .hlm_live_real_session_v1 import real_session_active

HLM_REAL_OWNER = "HLM_REAL"

HEDGE_ACTIONS_OWNERSHIP_LIFECYCLE = frozenset(
    {"hedge_open_50", "hedge_close_25", "re_hedge_50", "initial_long_tp"}
)

REAL_EXCHANGE_META_KEYS = (
    "hlm_exchange_order_id",
    "hlm_exchange_trigger_price",
    "hlm_exchange_order_link_id",
    "hlm_exit_kind",
    "exchange_status",
)


def _norm_oid(val: Any) -> str:
    return str(val or "").strip()


def _drawing_meta(drawing: Any) -> dict[str, Any]:
    if drawing is None:
        return {}
    return dict(getattr(drawing, "metadata", None) or {})


def session_real_session_active(
    session: dict[str, Any] | None,
    *,
    symbol: str = "",
    live_setup_id: str = "",
) -> bool:
    """In-memory session doc wins over on-disk reload (flat reconcile persist ordering)."""
    sess = session or {}
    if "real_session_active" in sess:
        return bool(sess.get("real_session_active"))
    sym = str(symbol or sess.get("symbol") or "").upper()
    sid = str(live_setup_id or sess.get("live_setup_id") or "")
    if sym and sid:
        return real_session_active(sym, sid)
    return False


def build_cached_flat_snapshot_for_drawing_repair(
    session: dict[str, Any] | None,
    preview: dict[str, Any] | None,
) -> dict[str, Any]:
    """Light-path flat proof from persisted session + preview ref (no REST)."""
    from .hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS

    sess = session or {}
    if session_real_session_active(sess):
        return {"ok": False, "blocked": True, "reason": "real_session_active"}
    if str(sess.get("entry_submit_status") or "") != FLAT_RECONCILE_STATUS:
        return {"ok": False, "blocked": True, "reason": "not_flat_reconciled"}
    ref = dict((preview or {}).get("exchange_snapshot_ref") or {})
    try:
        long_q = Decimal(str(ref.get("long_qty") or "0"))
        short_q = Decimal(str(ref.get("short_qty") or "0"))
    except (InvalidOperation, ValueError):
        return {"ok": False, "blocked": True, "reason": "invalid_cached_snapshot"}
    ooc = int(ref.get("open_orders_count") or ref.get("open_orders_total") or 0)
    return {
        "ok": True,
        "long_qty": float(long_q),
        "short_qty": float(short_q),
        "open_orders_total": ooc,
        "entry_open_matches": 0,
        "source": "cached_preview_ref",
    }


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


def _lifecycle_blocks_real_drawing_release(
    sess: dict[str, Any],
    drawing_meta: dict[str, Any],
) -> dict[str, Any] | None:
    """Fail-closed when P1HFG lifecycle still owns an active automatic exit order."""
    from .hlm_hedge_lifecycle_v1 import TERMINAL_TP

    action = str(drawing_meta.get("hedge_action") or "")
    lc = dict(sess.get("hedge_lifecycle_p1hfg") or {})
    meta_oid = _norm_oid(drawing_meta.get("hlm_exchange_order_id"))
    if action == "hedge_close_25" and lc.get("tp_ack"):
        tp_oid = _norm_oid(lc.get("tp_order_id"))
        if tp_oid and meta_oid == tp_oid:
            st = str(lc.get("tp_state") or "")
            if st not in TERMINAL_TP:
                return {
                    "ok": False,
                    "blocked": True,
                    "reason": "partial_tp_lifecycle_active",
                    "tp_state": st or None,
                    "order_id": tp_oid,
                }
    if action == "re_hedge_50":
        rh_oid = _norm_oid(lc.get("rehedge_order_id"))
        if rh_oid and meta_oid == rh_oid:
            st = str(lc.get("rehedge_state") or "")
            if st in ("REHEDGE_ACTIVE", "REHEDGE_SUBMITTING", "REHEDGE_UNKNOWN"):
                return {
                    "ok": False,
                    "blocked": True,
                    "reason": "rehedge_lifecycle_active",
                    "rehedge_state": st,
                    "order_id": rh_oid,
                }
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
    lifecycle_block = _lifecycle_blocks_real_drawing_release(sess, drawing_meta)
    if lifecycle_block is not None:
        return lifecycle_block
    sym = str(sess.get("symbol") or "").upper()
    sid = str(sess.get("live_setup_id") or "")
    if session_real_session_active(sess, symbol=sym, live_setup_id=sid):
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


def _ownership_for_terminal_hedge_line(
    session: dict[str, Any] | None,
    line: dict[str, Any],
    meta: dict[str, Any],
    order_id: str,
) -> dict[str, Any] | None:
    from .hlm_setup_actions_v1 import HEDGE_CLOSE_25, RE_HEDGE_50

    ha = str(meta.get("hedge_action") or line.get("hedge_action") or "")
    action = {"hedge_close_25": HEDGE_CLOSE_25, "re_hedge_50": RE_HEDGE_50}.get(ha)
    if not action:
        return None
    sess = session or {}
    return {
        "ownership": "owned",
        "action": action,
        "live_line_ref": str(line.get("live_line_ref") or "") or None,
        "order_id": order_id,
        "symbol": sess.get("symbol"),
        "live_setup_id": sess.get("live_setup_id"),
    }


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
    lines = _preview_hedge_ownership_lines(preview)
    if not lines:
        return {"ok": True, "released": [], "skipped": "no_action_lines"}

    omap = dict((session or {}).get("order_map") or {})
    released: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    seen_dids: set[str] = set()
    for line in lines:
        if not isinstance(line, dict):
            continue
        did = str(line.get("sim_drawing_id") or "").strip()
        if not did or did in seen_dids:
            continue
        seen_dids.add(did)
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
        if terminal and terminal.get("terminal_confirmed") and session is not None:
            own = _ownership_for_terminal_hedge_line(session, line, meta, oid)
            if own:
                from .hlm_order_exchange_lifecycle_integration_v1 import (
                    sync_owned_binding_from_order_terminal_proof,
                )

                terminal_row = dict(terminal)
                if oid:
                    terminal_row.setdefault("order_id", oid)
                if link:
                    terminal_row.setdefault("order_link_id", link)
                sync_owned_binding_from_order_terminal_proof(
                    session,
                    ownership=own,
                    order_terminal=terminal_row,
                    preview=preview,
                    workspace=workspace,
                )
                d = workspace.drawings.get_drawing(did)
                meta = _drawing_meta(d)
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


def _preview_hedge_ownership_lines(preview: dict[str, Any] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line in (preview or {}).get("action_lines") or []:
        if not isinstance(line, dict):
            continue
        action = str(line.get("hedge_action") or "")
        if action not in HEDGE_ACTIONS_OWNERSHIP_LIFECYCLE:
            continue
        did = str(line.get("sim_drawing_id") or "").strip()
        if not did or did in seen:
            continue
        seen.add(did)
        out.append(line)
    return out


def preview_has_stale_real_hedge_drawings(workspace: Any, preview: dict[str, Any] | None) -> bool:
    for line in _preview_hedge_ownership_lines(preview):
        did = str(line.get("sim_drawing_id") or "")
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
    if session_real_session_active(sess, symbol=sym, live_setup_id=sid):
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


def maybe_repair_stale_real_hedge_drawings_light(
    workspace: Any,
    *,
    symbol: str,
    live_setup_id: str,
    session: dict[str, Any] | None,
    preview: dict[str, Any] | None,
    executor: Any | None = None,
    operator: str = "hlm_stale_real_drawing_repair_light",
) -> dict[str, Any] | None:
    """Prepared-mode repair without REST snapshot fetches (UI light poll)."""
    if not preview_has_stale_real_hedge_drawings(workspace, preview):
        return None
    snap = build_cached_flat_snapshot_for_drawing_repair(session, preview)
    if not snap.get("ok"):
        return None
    ex = executor
    if ex is None:
        try:
            from .hlm_live_real_session_v1 import HlmLiveRealSession
            from .hlm_live_store_v1 import preview_root as _preview_root

            ex = HlmLiveRealSession.open(
                str(symbol or "").upper(),
                str(live_setup_id or ""),
                preview_root=_preview_root(),
            ).executor
        except Exception:
            return {"ok": False, "blocked": True, "reason": "no_executor_for_terminal_proof"}
    return maybe_repair_stale_real_hedge_drawings(
        workspace,
        symbol=symbol,
        live_setup_id=live_setup_id,
        session=session,
        preview=preview,
        exchange_snapshot=snap,
        open_orders=[],
        executor=ex,
        operator=operator,
    )