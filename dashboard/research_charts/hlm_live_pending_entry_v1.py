"""Pending Limit entry session — ownership vs hedge-ready `real_session_active`."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal

from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_live_entry_submit_v1 import EntrySubmitStatus, entry_allows_live_session

PENDING_ENTRY_STATUSES: frozenset[EntrySubmitStatus] = frozenset(
    {"SUBMIT_PENDING", "EXCHANGE_ACCEPTED", "UNKNOWN_RECONCILIATION_REQUIRED"}
)


def pending_entry_session_active(doc: dict[str, Any] | None) -> bool:
    if not doc or doc.get("entry_cancelled"):
        return False
    status = doc.get("entry_submit_status")
    if status not in PENDING_ENTRY_STATUSES:
        return False
    omap = doc.get("order_map") or {}
    entry = omap.get(LIVE_ENTRY_REF) or {}
    return bool(entry.get("order_id") or entry.get("order_link_id"))


def hlm_symbol_session_owned(doc: dict[str, Any] | None) -> bool:
    """HLM owns symbol coordination while pending entry or full REAL session."""
    if not doc:
        return False
    if doc.get("real_session_active"):
        return True
    from .hlm_flat_accounting_recovery_v1 import session_accounting_recovery_pending

    if session_accounting_recovery_pending(doc):
        return True
    return pending_entry_session_active(doc)


def limit_entry_exchange_accepted(
    *,
    entry_submit_status: EntrySubmitStatus | None,
    adopt: bool,
    entry_type: str,
    actual_exchange_writes: int,
) -> bool:
    if adopt or actual_exchange_writes <= 0:
        return False
    if str(entry_type or "").strip().lower() != "limit":
        return False
    return entry_submit_status in ("EXCHANGE_ACCEPTED", "UNKNOWN_RECONCILIATION_REQUIRED")


def sync_pending_entry_order_binding(
    doc: dict[str, Any],
    *,
    symbol: str,
    live_setup_id: str,
    open_orders: list[dict[str, Any]] | None = None,
    preview: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Bind orderId/limit price from exchange open orders (read-only)."""
    from decimal import Decimal

    from .hlm_instrument_precision_v1 import round_trade_price
    from .hlm_live_entry_amend_v1 import resolve_entry_open_order
    from .hlm_live_real_store_v1 import persist_real_session_patch
    from .hlm_live_store_v1 import save_preview

    sym = symbol.upper()
    out: dict[str, Any] = {"ok": True, "updated": False}
    if not pending_entry_session_active(doc):
        out["skipped"] = "no_pending_entry"
        return out

    orders = list(open_orders or [])
    if not orders:
        try:
            from .hlm_bybit_readonly_v1 import fetch_open_orders

            bundle = fetch_open_orders(sym)
            if isinstance(bundle, dict) and bundle.get("ok"):
                orders = list(bundle.get("orders") or [])
        except Exception as exc:
            out["fetch_error"] = str(exc)[:120]

    open_row = resolve_entry_open_order(
        symbol=sym,
        setup_id=live_setup_id,
        session=doc,
        open_orders=orders,
    )
    if not open_row:
        out["reason"] = "no_open_entry_row"
        return out

    changed = False
    omap = dict(doc.get("order_map") or {})
    entry = dict(omap.get(LIVE_ENTRY_REF) or {})
    oid = str(open_row.get("orderId") or "").strip()
    if oid and str(entry.get("order_id") or "") != oid:
        entry["order_id"] = oid
        changed = True
    link = str(open_row.get("orderLinkId") or "").strip()
    if link and str(entry.get("order_link_id") or "") != link:
        entry["order_link_id"] = link
        changed = True
    omap[LIVE_ENTRY_REF] = entry
    doc["order_map"] = omap

    raw_px = open_row.get("price")
    leaves = open_row.get("leavesQty") or open_row.get("qty")
    if raw_px is not None:
        px = format(round_trade_price(sym, Decimal(str(raw_px))), "f")
        if str(doc.get("entry_limit_price_exchange") or "") != px:
            doc["entry_limit_price_exchange"] = px
            changed = True
        if preview is not None:
            strat = dict(preview.get("strategy") or {})
            if str(strat.get("limit_price") or "") != px:
                strat["limit_price"] = px
                preview["strategy"] = strat
                changed = True

    if leaves is not None and preview is not None:
        strat = dict(preview.get("strategy") or {})
        lq = format(Decimal(str(leaves)), "f")
        if str(strat.get("planned_long_qty") or "") != lq:
            strat["planned_long_qty"] = lq
            preview["strategy"] = strat
            changed = True

    if changed:
        persist_real_session_patch(
            sym,
            live_setup_id,
            {
                "order_map": doc.get("order_map"),
                "entry_limit_price_exchange": doc.get("entry_limit_price_exchange"),
            },
        )
        if preview is not None and preview.get("symbol"):
            from .hlm_live_store_v1 import resolve_live_preview_dir

            try:
                save_preview(preview, root=resolve_live_preview_dir())
            except Exception:
                pass
        out["updated"] = True
        out["order_id"] = oid
        out["order_link_id"] = link or entry.get("order_link_id")
        out["limit_price_exchange"] = doc.get("entry_limit_price_exchange")
        out["leaves_qty"] = str(leaves) if leaves is not None else None
    return out


def pending_entry_display_payload(
    doc: dict[str, Any] | None,
    *,
    preview: dict[str, Any] | None = None,
    open_orders: list[dict[str, Any]] | None = None,
    symbol: str,
    live_setup_id: str,
) -> dict[str, Any] | None:
    if not doc or not pending_entry_session_active(doc):
        return None
    from .hlm_live_entry_amend_v1 import resolve_entry_open_order

    strat = (preview or {}).get("strategy") or {}
    open_row = resolve_entry_open_order(
        symbol=symbol.upper(),
        setup_id=live_setup_id,
        session=doc,
        open_orders=open_orders,
    )
    map_row = (doc.get("order_map") or {}).get(LIVE_ENTRY_REF) or {}
    return {
        "active": True,
        "entry_submit_status": doc.get("entry_submit_status"),
        "limit_price": (
            (open_row or {}).get("price")
            or doc.get("entry_limit_price_exchange")
            or strat.get("limit_price")
        ),
        "qty": (open_row or {}).get("leavesQty") or (open_row or {}).get("qty") or strat.get("planned_long_qty"),
        "order_id": (open_row or {}).get("orderId") or map_row.get("order_id"),
        "order_link_id": (open_row or {}).get("orderLinkId") or map_row.get("order_link_id"),
        "order_status": (open_row or {}).get("orderStatus"),
    }


def apply_real_pending_entry_to_status(status: dict[str, Any], symbol: str) -> dict[str, Any]:
    """Panel fields when REAL limit entry is pending (not SIM snapshot)."""
    from .hlm_live_real_store_v1 import load_real_session
    from .hlm_live_store_v1 import live_setup_id_from_hedge, load_preview, resolve_live_preview_dir
    from .hlm_setup_registry_v1 import setup_id_for_symbol

    sym = str(symbol or "").upper()
    setup = setup_id_for_symbol(sym)
    if not setup:
        return status
    sid = live_setup_id_from_hedge(setup)
    doc = load_real_session(sym, sid)
    if not doc:
        return status
    if not pending_entry_session_active(doc):
        if doc.get("entry_submit_inflight") or doc.get("entry_amend_inflight"):
            out = dict(status)
            out["real_entry_coordination_active"] = True
            out["pending_entry_session_active"] = False
            out["real_pending_entry"] = {
                "active": False,
                "entry_submit_inflight": bool(doc.get("entry_submit_inflight")),
                "entry_amend_inflight": bool(doc.get("entry_amend_inflight")),
            }
            return out
        return status
    preview = load_preview(sym, sid, root=resolve_live_preview_dir())
    open_orders: list[dict[str, Any]] = []
    try:
        from .hlm_bybit_readonly_v1 import fetch_open_orders

        bundle = fetch_open_orders(sym)
        if bundle.get("ok"):
            open_orders = list(bundle.get("orders") or [])
    except Exception:
        pass
    sync_pending_entry_order_binding(
        doc,
        symbol=sym,
        live_setup_id=sid,
        open_orders=open_orders,
        preview=preview,
    )
    disp = pending_entry_display_payload(
        doc, preview=preview, open_orders=open_orders, symbol=sym, live_setup_id=sid
    )
    out = dict(status)
    out["data_source"] = "BYBIT_READONLY"
    out["snapshot_status"] = "active"
    out["simulation"] = False
    out["pending_entry_session_active"] = True
    out["real_pending_entry"] = disp
    if doc.get("entry_amend_inflight"):
        if isinstance(disp, dict):
            disp = {**disp, "entry_amend_inflight": True}
            out["real_pending_entry"] = disp
    ex_ord = dict(out.get("exit_orders") or {})
    ex_ord["position_source"] = "EXCHANGE_PENDING_ENTRY"
    out["exit_orders"] = ex_ord
    if disp and disp.get("limit_price") is not None:
        pos = dict(out.get("position") or {})
        pos["mark_price"] = pos.get("mark_price") or out.get("position", {}).get("mark_price")
        out["position"] = pos
    return out


def pending_entry_pre_amend_reconcile(
    *,
    symbol: str,
    live_setup_id: str,
    doc: dict[str, Any],
    preview: dict[str, Any] | None = None,
    preview_root: Any = None,
    persist_preview: bool = False,
    open_orders: list[dict[str, Any]] | None = None,
    executor: Any | None = None,
    interactive_amend: bool = False,
) -> dict[str, Any]:
    """Bind + open-row status check without multi-second terminal polling."""
    from .hlm_live_entry_amend_v1 import resolve_entry_open_order
    from .hlm_live_order_terminal_v1 import TERMINAL_STATUSES, _norm_status

    sym = symbol.upper()
    out: dict[str, Any] = {"ok": True, "actual_exchange_writes": 0}
    if not pending_entry_session_active(doc):
        out["skipped"] = "no_pending_entry"
        return out
    orders = list(open_orders or [])
    if not orders and executor is not None:
        om = executor._om_or_load() if hasattr(executor, "_om_or_load") else executor
        try:
            from .hlm_entry_amend_timing_v1 import current_timing

            if current_timing():
                current_timing().note_rest_read(1)
            orders = list(om.fetch_open_orders(sym, category="linear") or [])
        except Exception as exc:
            out["fetch_error"] = str(exc)[:120]
    out["entry_bind"] = sync_pending_entry_order_binding(
        doc,
        symbol=sym,
        live_setup_id=live_setup_id,
        open_orders=orders,
        preview=preview if persist_preview else None,
    )
    mapped = (doc.get("order_map") or {}).get(LIVE_ENTRY_REF) or {}
    if not (mapped.get("order_id") or mapped.get("order_link_id")):
        out["ok"] = False
        out["needs_full_reconcile"] = True
        out["reason"] = "entry_reconciliation_required"
        return out
    open_row = resolve_entry_open_order(
        symbol=sym, setup_id=live_setup_id, session=doc, open_orders=orders
    )
    if not open_row:
        out["ok"] = False
        if interactive_amend:
            out["blocked"] = True
            out["reason"] = "no_open_entry_order_on_exchange"
            out["needs_lifecycle_reconcile"] = True
        else:
            out["needs_full_reconcile"] = True
            out["reason"] = "no_open_entry_row"
        return out
    st = _norm_status(str(open_row.get("orderStatus") or ""))
    if st == "filled":
        out["ok"] = False
        if interactive_amend:
            out["blocked"] = True
            out["reason"] = "entry_order_already_filled"
            out["needs_lifecycle_reconcile"] = True
        else:
            out["needs_full_reconcile"] = True
            out["reason"] = "entry_order_already_filled"
        return out
    if st in TERMINAL_STATUSES:
        out["ok"] = False
        if interactive_amend:
            out["blocked"] = True
            out["reason"] = "entry_order_terminal"
            out["needs_lifecycle_reconcile"] = True
        else:
            out["needs_full_reconcile"] = True
            out["reason"] = "entry_order_terminal"
        return out
    out["open_row"] = open_row
    return out


def _attach_pending_entry_position_authority(
    out: dict[str, Any],
    *,
    symbol: str,
    live_setup_id: str,
    session_doc: dict[str, Any],
    reconcile: dict[str, Any] | None,
    long_qty_probe: Decimal,
    short_qty_probe: Decimal,
    priority_ws_fill: bool,
) -> None:
    from .hlm_position_authority_integration_v1 import (
        attach_position_authority,
        update_position_authority_from_hints,
        update_position_authority_from_reconcile,
        ws_position_hint_from_probe,
    )

    trade_generation = session_doc.get("trade_generation")
    if reconcile is not None:
        _, bundle = update_position_authority_from_reconcile(
            symbol=symbol,
            live_setup_id=live_setup_id,
            trade_generation=trade_generation,
            reconcile=reconcile,
            ws_position_hint=ws_position_hint_from_probe(
                long_qty=long_qty_probe if long_qty_probe > 0 else None,
                short_qty=short_qty_probe if short_qty_probe > 0 else None,
                source="pending_entry_ws_priority" if priority_ws_fill else "pending_entry_rest",
            ),
        )
        attach_position_authority(out, bundle)
        return
    if long_qty_probe > 0 or short_qty_probe > 0:
        bundle = update_position_authority_from_hints(
            symbol=symbol,
            live_setup_id=live_setup_id,
            trade_generation=trade_generation,
            ws_position_hint=ws_position_hint_from_probe(
                long_qty=long_qty_probe if long_qty_probe > 0 else None,
                short_qty=short_qty_probe if short_qty_probe > 0 else None,
                source="pending_entry_ws_priority",
            ),
        )
        attach_position_authority(out, bundle)


def reconcile_pending_entry_session(
    *,
    symbol: str,
    live_setup_id: str,
    doc: dict[str, Any],
    executor: Any,
    preview: dict[str, Any] | None = None,
    preview_root: Any = None,
    persist_preview: bool = False,
    open_orders: list[dict[str, Any]] | None = None,
    interactive_amend: bool = False,
    priority_ws_fill: bool = False,
    background_periodic: bool = False,
    priority_entry_qty_probe: Decimal | None = None,
) -> dict[str, Any]:
    """Read-only exchange poll; may persist session/preview when fill promotes session."""
    from .hlm_live_order_terminal_v1 import resolve_order_terminal, _norm_status
    from .hlm_live_real_store_v1 import persist_real_session_patch
    from .hlm_live_store_v1 import save_preview
    from .hlm_exit_state_v1 import init_real_exit_state_from_preview

    sym = symbol.upper()
    out: dict[str, Any] = {
        "ok": True,
        "pending_before": pending_entry_session_active(doc),
        "actual_exchange_writes": 0,
        "promoted_to_real_session": False,
    }
    if not pending_entry_session_active(doc):
        out["skipped"] = "no_pending_entry"
        return out

    primary_side = str(doc.get("primary_side") or (preview or {}).get("primary_side") or "long").lower()

    om = executor._om_or_load() if hasattr(executor, "_om_or_load") else executor

    long_qty = Decimal("0")
    short_qty = Decimal("0")
    positions_reconcile_rec: dict[str, Any] | None = None
    try:
        rec = executor.reconcile_positions(symbol=sym)
        positions_reconcile_rec = rec
        positions = rec.get("positions")
        if isinstance(positions, dict) and positions.get("ok"):
            for row in list(positions.get("long") or []):
                q = Decimal(str(row.get("size") or row.get("qty") or "0"))
                if q > 0:
                    long_qty = q
                    break
            for row in list(positions.get("short") or []):
                q = Decimal(str(row.get("size") or row.get("qty") or "0"))
                if q > 0:
                    short_qty = q
                    break
        elif isinstance(positions, list):
            for row in positions:
                idx = int(row.get("positionIdx") or 0)
                q = Decimal(str(row.get("size") or row.get("qty") or "0"))
                if idx == 1 and q > 0:
                    long_qty = q
                elif idx == 2 and q > 0:
                    short_qty = q
    except Exception as exc:
        out["position_probe_error"] = str(exc)[:120]
    if (
        priority_ws_fill
        and priority_entry_qty_probe is not None
        and priority_entry_qty_probe > 0
    ):
        if primary_side == "short":
            short_qty = max(short_qty, priority_entry_qty_probe)
        else:
            long_qty = max(long_qty, priority_entry_qty_probe)
    out["long_qty_probe"] = format(long_qty, "f")
    out["short_qty_probe"] = format(short_qty, "f")
    entry_qty = short_qty if primary_side == "short" else long_qty

    open_for_bind: list[dict[str, Any]] = list(open_orders or [])
    skip_open_fetch = priority_ws_fill and entry_qty > 0
    if not open_for_bind and not skip_open_fetch:
        try:
            from .hlm_entry_amend_timing_v1 import current_timing

            if current_timing():
                current_timing().note_rest_read(1)
            open_for_bind = list(om.fetch_open_orders(sym, category="linear") or [])
        except Exception:
            pass
    out["entry_bind"] = sync_pending_entry_order_binding(
        doc,
        symbol=sym,
        live_setup_id=live_setup_id,
        open_orders=open_for_bind,
        preview=preview if persist_preview else None,
    )

    mapped = (doc.get("order_map") or {}).get(LIVE_ENTRY_REF) or {}
    if priority_ws_fill and entry_qty > 0:
        terminal = {
            "terminal_confirmed": True,
            "status": "Filled",
            "via": "ws_priority_position_probe",
            "ok": True,
        }
        out["terminal_probe"] = {
            "terminal_confirmed": True,
            "status": "Filled",
            "via": "ws_priority_position_probe",
            "skipped_slow_poll": True,
        }
    else:
        if priority_ws_fill:
            terminal_timeout = 0.6
            poll_sec = 0.12
        elif interactive_amend:
            terminal_timeout = 0.35
            poll_sec = 0.12
        elif background_periodic:
            terminal_timeout = 1.0
            poll_sec = 0.2
        else:
            terminal_timeout = 4.0
            poll_sec = 0.25
        terminal = resolve_order_terminal(
            om,
            symbol=sym,
            order_id=mapped.get("order_id") or None,
            order_link_id=mapped.get("order_link_id") or None,
            timeout=terminal_timeout,
            poll_sec=poll_sec,
        )
        out["terminal_probe"] = {
            "terminal_confirmed": terminal.get("terminal_confirmed"),
            "status": terminal.get("status"),
            "via": terminal.get("via"),
        }

    new_status: EntrySubmitStatus | None = doc.get("entry_submit_status")
    if entry_qty > 0:
        new_status = "ORDER_CONFIRMED"
    elif terminal.get("terminal_confirmed"):
        st = _norm_status(str(terminal.get("status") or ""))
        if st == "filled":
            new_status = "ORDER_CONFIRMED"
        elif st in ("cancelled", "deactivated", "rejected", "partiallyfilledcanceled"):
            from .hlm_live_entry_terminal_reconcile_v1 import atomic_release_mapped_entry, classify_entry_terminal

            open_row = None
            for row in open_for_bind:
                oid = str(mapped.get("order_id") or "")
                if oid and str(row.get("orderId") or "") == oid:
                    open_row = row
                    break
            outcome, meta = classify_entry_terminal(
                history_row=None,
                terminal_probe=terminal,
                open_row=open_row,
                long_qty=entry_qty,
            )
            if outcome in ("cancelled_no_fill", "cancelled_after_partial", "rejected", "filled"):
                mapping = dict(mapped)
                atomic_release_mapped_entry(
                    doc,
                    preview=preview,
                    outcome=outcome if outcome != "filled" else "cancelled_no_fill",
                    meta={
                        "order_id": meta.get("order_id") or mapping.get("order_id"),
                        "order_link_id": meta.get("order_link_id") or mapping.get("order_link_id"),
                        "price": meta.get("price") or mapping.get("confirmed_limit_price"),
                        "cum_exec_qty": meta.get("cum_exec_qty"),
                        "cancel_type": meta.get("cancel_type"),
                    },
                    mapping=mapping,
                    persist_preview=persist_preview,
                    preview_root=preview_root,
                )
                out["atomic_terminal_release"] = True
                out["terminal_outcome"] = outcome
                out["entry_submit_status"] = doc.get("entry_submit_status")
                out["real_session_active"] = bool(doc.get("real_session_active"))
                out["pending_entry_session_active"] = pending_entry_session_active(doc)
                _attach_pending_entry_position_authority(
                    out,
                    symbol=sym,
                    live_setup_id=live_setup_id,
                    session_doc=doc,
                    reconcile=positions_reconcile_rec,
                    long_qty_probe=long_qty,
                    short_qty_probe=short_qty,
                    priority_ws_fill=priority_ws_fill,
                )
                return out
            new_status = "DEFINITIVELY_REJECTED"

    if new_status != doc.get("entry_submit_status"):
        doc["entry_submit_status"] = new_status

    entry_type = str((preview or {}).get("strategy", {}).get("entry_type") or "Limit")
    session_live = entry_allows_live_session(new_status, adopt=False, entry_type=entry_type)
    if entry_qty > 0:
        omap = dict(doc.get("order_map") or {})
        if omap.pop(LIVE_ENTRY_REF, None) is not None:
            doc["order_map"] = omap
            out["entry_order_map_cleared_on_fill"] = True
    if session_live and not doc.get("real_session_active"):
        doc["real_session_active"] = True
        doc["pending_entry_session_active"] = False
        out["promoted_to_real_session"] = True
        if preview is not None:
            init_real_exit_state_from_preview(preview)
            preview["real_session_active"] = True
            if preview_root is not None and persist_preview:
                save_preview(preview, root=preview_root)
        from .hlm_live_real_worker_bridge_v1 import get_engine

        get_engine(symbol=sym, setup_id=live_setup_id)
    elif session_live and entry_qty > 0 and out.get("pending_before"):
        if doc.get("pending_entry_session_active"):
            doc["pending_entry_session_active"] = False
        out["promoted_to_real_session"] = True
        if preview is not None and not preview.get("real_session_active"):
            init_real_exit_state_from_preview(preview)
            preview["real_session_active"] = True
            if preview_root is not None and persist_preview:
                save_preview(preview, root=preview_root)
    else:
        doc["pending_entry_session_active"] = pending_entry_session_active(doc)

    if new_status == "ORDER_CONFIRMED":
        if primary_side == "short":
            from .hlm_trade_coordinator_v1 import finalize_main_short_open_pending_intent_on_entry_confirmed

            fin_pi = finalize_main_short_open_pending_intent_on_entry_confirmed(
                session_doc=doc,
                symbol=sym,
                live_setup_id=live_setup_id,
                entry_order_id=str(mapped.get("order_id") or "") or None,
                entry_order_link_id=str(mapped.get("order_link_id") or "") or None,
            )
            pi_key = "main_short_open_pending_intent"
        else:
            from .hlm_trade_coordinator_v1 import finalize_main_long_open_pending_intent_on_entry_confirmed

            fin_pi = finalize_main_long_open_pending_intent_on_entry_confirmed(
                session_doc=doc,
                symbol=sym,
                live_setup_id=live_setup_id,
                entry_order_id=str(mapped.get("order_id") or "") or None,
                entry_order_link_id=str(mapped.get("order_link_id") or "") or None,
            )
            pi_key = "main_long_open_pending_intent"
        if fin_pi is not None:
            out[pi_key] = {
                "status": fin_pi.get("status"),
                "outcome": fin_pi.get("outcome"),
                "action_id": fin_pi.get("action_id"),
            }

    persist_real_session_patch(sym, live_setup_id, doc)
    out["entry_submit_status"] = new_status
    out["real_session_active"] = bool(doc.get("real_session_active"))
    out["pending_entry_session_active"] = pending_entry_session_active(doc)
    _attach_pending_entry_position_authority(
        out,
        symbol=sym,
        live_setup_id=live_setup_id,
        session_doc=doc,
        reconcile=positions_reconcile_rec,
        long_qty_probe=long_qty,
        short_qty_probe=short_qty,
        priority_ws_fill=priority_ws_fill,
    )
    return out