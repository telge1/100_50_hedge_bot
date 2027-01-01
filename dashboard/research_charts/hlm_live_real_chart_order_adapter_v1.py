"""REAL chart-bound exchange orders — shared lifecycle contract (Long Limit baseline).

Ordertyp-spezifische Ausführung lebt in Execution-Adaptern; Binding/Confirm folgen einem Schema.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_hedge_schema_v1 import EXECUTION_STATUS_ACTIVE, EXECUTION_STATUS_DRAFT, EXECUTION_STATUS_FILLED

# Exit overlay / drag_handler kinds (hlm-exit:<setup>:<kind>)
KIND_LONG_LIMIT = "long_limit_real"
KIND_HEDGE_STOP_MARKET = "hedge_open_real"
KIND_HEDGE_CLOSE_PARTIAL_TP = "hedge_close_25_real"
KIND_HEDGE_CLOSE_REST_REAL = "hedge_close_rest_real"


def resolve_submit_order_id(submit_out: dict[str, Any] | None) -> str | None:
    if not submit_out:
        return None
    confirm = submit_out.get("confirm") or {}
    oid = confirm.get("order_id") or submit_out.get("order_id")
    if oid:
        return str(oid)
    placed = submit_out.get("placed")
    if isinstance(placed, dict):
        res = placed.get("result") or placed
        if isinstance(res, dict) and res.get("orderId"):
            return str(res["orderId"])
    return None


def resolve_submit_order_link(submit_out: dict[str, Any] | None, prep: dict[str, Any] | None) -> str | None:
    if prep and prep.get("order_link_id"):
        return str(prep["order_link_id"])
    confirm = (submit_out or {}).get("confirm") or {}
    if confirm.get("order_link_id"):
        return str(confirm["order_link_id"])
    return None


def confirm_create_after_ack(
    order_manager: Any,
    *,
    symbol: str,
    request_body: dict[str, Any],
    order_id: str | None,
    order_link_id: str | None,
) -> dict[str, Any]:
    """Post-create confirmation — limit entry vs conditional hedge (no terminal wait for open)."""
    from .hlm_live_hedge_conditional_confirm_v1 import _is_hedge_stop_market_body, confirm_hedge_stop_market_create
    from .hlm_live_real_execution_v1 import _is_gtc_limit_entry_body

    body = dict(request_body or {})
    if _is_gtc_limit_entry_body(body):
        from .hlm_live_entry_create_confirm_v1 import confirm_entry_limit_create

        return confirm_entry_limit_create(
            order_manager,
            symbol=symbol,
            order_id=str(order_id) if order_id else None,
            order_link_id=order_link_id,
            expected_price=str(body.get("price") or ""),
            expected_qty=str(body.get("qty") or "") or None,
            expected_side=str(body.get("side") or "Buy"),
            expected_position_idx=int(body.get("positionIdx") or body.get("position_idx") or 1),
        )
    if _is_hedge_stop_market_body(body):
        return confirm_hedge_stop_market_create(
            order_manager,
            symbol=symbol,
            order_id=str(order_id) if order_id else None,
            order_link_id=order_link_id,
            expected_trigger=str(body.get("triggerPrice") or ""),
            expected_qty=str(body.get("qty") or "") or None,
            expected_side=str(body.get("side") or "") or None,
            expected_position_idx=int(body.get("positionIdx") or body.get("position_idx") or 0) or None,
            expected_reduce_only=body.get("reduceOnly") in (True, "true", "True", 1),
        )
    from .hlm_live_order_terminal_v1 import resolve_order_terminal

    return resolve_order_terminal(
        order_manager,
        symbol=symbol.upper(),
        order_id=order_id,
        order_link_id=order_link_id,
        timeout=8.0,
    )


def mark_prepared_order_exchange_active(
    preview: dict[str, Any],
    *,
    live_line_ref: str,
    order_id: str,
    order_link_id: str | None,
    trigger_price: str | None,
    actions: frozenset[str] | None = None,
) -> bool:
    allowed = actions or frozenset({"hedge_open_50", "re_hedge_50"})
    changed = False
    prepared = list(preview.get("prepared_orders") or [])
    for po in prepared:
        if str(po.get("live_line_ref") or "") != str(live_line_ref):
            continue
        if po.get("action") not in allowed:
            continue
        po["prepare_only"] = False
        po["exchange_submitted"] = True
        po["exchange_order_id"] = order_id
        if order_link_id:
            po["order_link_id"] = order_link_id
        if trigger_price:
            po.setdefault("body", {})
            if isinstance(po["body"], dict):
                po["body"]["triggerPrice"] = trigger_price
        po["exchange_verification"] = "EXCHANGE_CONDITIONAL_CONFIRMED"
        changed = True
    if changed:
        preview["prepared_orders"] = prepared
    return changed


def bind_chart_line_to_exchange(
    session_doc: dict[str, Any],
    preview: dict[str, Any],
    *,
    live_line_ref: str,
    line: dict[str, Any],
    prep: dict[str, Any],
    submit_out: dict[str, Any],
    confirm: dict[str, Any] | None = None,
    workspace: Any | None = None,
    chart_kind: str = KIND_HEDGE_STOP_MARKET,
    generation: int | None = None,
) -> dict[str, Any]:
    """Persist order_map + preview line + drawing after confirmed create (Long Limit baseline fields)."""
    conf = dict(confirm or submit_out.get("confirm") or {})
    confirmed = bool(conf.get("ok") and conf.get("create_confirmed"))
    oid = str(conf.get("order_id") or resolve_submit_order_id(submit_out) or "")
    link = str(conf.get("order_link_id") or resolve_submit_order_link(submit_out, prep) or "")
    if not confirmed or not oid:
        pending_identity = {
            "order_id": resolve_submit_order_id(submit_out),
            "order_link_id": resolve_submit_order_link(submit_out, prep),
        }
        if pending_identity.get("order_id") or pending_identity.get("order_link_id"):
            session_doc.setdefault("hedge_submit_pending_identity", {})[live_line_ref] = {
                **{k: v for k, v in pending_identity.items() if v},
                "stored_at": "ambiguous_ack",
                "chart_kind": chart_kind,
            }
        return {
            "ok": False,
            "bound": False,
            "reason": conf.get("reason") or "not_confirmed",
            "pending_identity": pending_identity,
        }

    trig = conf.get("trigger_price") or (prep.get("body") or {}).get("triggerPrice")
    px_exchange = conf.get("price") or trig
    gen = generation if generation is not None else int(session_doc.get("entry_order_link_generation") or 1)
    omap = dict(session_doc.get("order_map") or {})
    omap[live_line_ref] = {
        "order_id": oid,
        "order_link_id": link,
        "confirmed_limit_price": str(px_exchange) if chart_kind == KIND_LONG_LIMIT and px_exchange else None,
        "confirmed_trigger_price": str(trig) if trig is not None else None,
        "hedge_action": str(line.get("hedge_action") or prep.get("action") or ""),
        "drawing_id": str(line.get("sim_drawing_id") or ""),
        "generation": gen,
        "chart_kind": chart_kind,
    }
    session_doc["order_map"] = omap
    session_doc.get("hedge_submit_pending_identity", {}).pop(live_line_ref, None)

    line["exchange_status"] = EXECUTION_STATUS_ACTIVE
    line["exchange_order_id"] = oid
    if trig:
        line["exchange_trigger_price"] = str(trig)
        line["trigger_price_exchange"] = str(trig)
    if px_exchange and chart_kind == KIND_LONG_LIMIT:
        line["exchange_limit_price"] = str(px_exchange)

    if chart_kind == KIND_HEDGE_STOP_MARKET:
        lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
        lc["hedge_order_id"] = oid
        if link:
            lc["hedge_order_link_id"] = link
        session_doc["hedge_lifecycle_p1hfg"] = lc
        mark_prepared_order_exchange_active(
            preview,
            live_line_ref=live_line_ref,
            order_id=oid,
            order_link_id=link or None,
            trigger_price=str(trig) if trig is not None else None,
        )

    drawing_sync = _sync_drawing_exchange_binding(
        workspace,
        line=line,
        preview=preview,
        order_id=oid,
        link=link,
        trigger=str(trig) if trig is not None else None,
    )
    return {
        "ok": True,
        "bound": True,
        "order_id": oid,
        "order_link_id": link,
        "trigger_price": trig,
        "live_line_ref": live_line_ref,
        "drawing_id": line.get("sim_drawing_id"),
        "chart_kind": chart_kind,
        "drawing_sync": drawing_sync,
    }


def resolve_chart_workspace() -> Any | None:
    try:
        from .workspace_session import get_workspace

        return get_workspace()
    except Exception:
        return None


def sync_automatic_real_chart_binding(
    *,
    preview: dict[str, Any] | None,
    line: dict[str, Any],
    resolved: dict[str, Any],
    workspace: Any | None = None,
    hlm_exit_kind: str | None = None,
) -> dict[str, Any]:
    """Promote persisted hline to HLM_REAL ACTIVE after automatic exchange create (partial TP / re-hedge)."""
    oid = str(resolved.get("order_id") or "")
    if not oid or not line:
        return {"ok": False, "skipped": "no_order_or_line"}
    link = resolved.get("order_link_id")
    trig = resolved.get("trigger_price")
    line["exchange_status"] = EXECUTION_STATUS_ACTIVE
    line["exchange_order_id"] = oid
    if trig:
        line["exchange_trigger_price"] = trig
        line["trigger_price_exchange"] = trig
        line["trigger_price_raw"] = trig
    ws = workspace if workspace is not None else resolve_chart_workspace()
    out = _sync_drawing_exchange_binding(
        ws,
        line=line,
        preview=preview or {},
        order_id=oid,
        link=str(link) if link else None,
        trigger=str(trig) if trig is not None else None,
        hlm_exit_kind=hlm_exit_kind,
    )
    try:
        from .hlm_execution_trace_v1 import trace_chart_line_canonical

        trace_chart_line_canonical(
            decision="automatic_real_chart_binding",
            drawing_id=str(line.get("sim_drawing_id") or "") or None,
            order_id=oid,
            hedge_action=str(line.get("hedge_action") or "") or None,
            representation="promoted_drawing",
            binding_ok=bool(out.get("ok")),
            binding_detail=out if isinstance(out, dict) else None,
            symbol=str((preview or {}).get("symbol") or ""),
            live_setup_id=str((preview or {}).get("live_setup_id") or ""),
        )
    except Exception:
        pass
    return out


def _norm_binding_order_id(val: Any) -> str:
    return str(val or "").strip()


def _owned_hedge_binding_order_ids_match(
    *,
    session_doc: dict[str, Any] | None,
    hedge_action: str,
    order_id: str,
    line: dict[str, Any],
    drawing_meta: dict[str, Any],
) -> bool:
    """Fail-closed: terminal event must match the currently bound order on all authoritative refs."""
    oid = _norm_binding_order_id(order_id)
    if not oid:
        return False
    candidates = {_norm_binding_order_id(drawing_meta.get("hlm_exchange_order_id"))}
    candidates.add(_norm_binding_order_id(line.get("exchange_order_id")))
    lc = dict((session_doc or {}).get("hedge_lifecycle_p1hfg") or {})
    if hedge_action == "hedge_close_25":
        candidates.add(_norm_binding_order_id(lc.get("tp_order_id")))
    elif hedge_action == "re_hedge_50":
        candidates.add(_norm_binding_order_id(lc.get("rehedge_order_id")))
    omap = dict((session_doc or {}).get("order_map") or {})
    ref = str(line.get("live_line_ref") or "")
    if ref and isinstance(omap.get(ref), dict):
        candidates.add(_norm_binding_order_id(omap[ref].get("order_id")))
    known = {c for c in candidates if c}
    if not known:
        return False
    return oid in known


def demote_terminal_owned_hedge_chart_binding(
    *,
    session_doc: dict[str, Any] | None,
    ownership: dict[str, Any] | None,
    order_id: str,
    terminal: str,
    preview: dict[str, Any] | None = None,
    workspace: Any | None = None,
) -> dict[str, Any]:
    """Retire ACTIVE REAL chart binding after exchange-terminal owned fill or cancel."""
    from .hlm_setup_actions_v1 import HEDGE_CLOSE_25, RE_HEDGE_50

    term = str(terminal or "").strip().lower()
    if term not in ("filled", "cancelled"):
        return {"ok": False, "skipped": "unsupported_terminal", "terminal": terminal}
    action = str((ownership or {}).get("action") or "")
    hedge_action = {
        HEDGE_CLOSE_25: "hedge_close_25",
        RE_HEDGE_50: "re_hedge_50",
    }.get(action)
    if not hedge_action:
        return {"ok": False, "skipped": "not_exit_hedge_action", "action": action}
    oid = _norm_binding_order_id(order_id or (ownership or {}).get("order_id"))
    if not oid:
        return {"ok": False, "skipped": "missing_order_id"}

    prev = preview
    if prev is None:
        try:
            from .hlm_live_store_v1 import load_preview, resolve_live_preview_dir

            sym = str((session_doc or {}).get("symbol") or (ownership or {}).get("symbol") or "").upper()
            sid = str((session_doc or {}).get("live_setup_id") or (ownership or {}).get("live_setup_id") or "")
            if sym and sid:
                prev = load_preview(sym, sid, root=resolve_live_preview_dir())
        except Exception:
            prev = None
    if not prev:
        return {"ok": False, "skipped": "no_preview"}

    live_ref = str((ownership or {}).get("live_line_ref") or "")
    hedge_line: dict[str, Any] | None = None
    for line in prev.get("action_lines") or []:
        if not isinstance(line, dict):
            continue
        if live_ref and str(line.get("live_line_ref") or "") == live_ref:
            hedge_line = line
            break
        if str(line.get("hedge_action") or "") == hedge_action:
            hedge_line = line
            break
    if hedge_line is None:
        return {"ok": False, "skipped": "no_preview_line", "hedge_action": hedge_action}
    sim_id = str(hedge_line.get("sim_drawing_id") or "")
    if not sim_id:
        return {"ok": False, "skipped": "missing_sim_drawing_id"}

    ws = workspace if workspace is not None else resolve_chart_workspace()
    drawing_meta: dict[str, Any] = {}
    if ws is not None:
        try:
            d0 = ws.drawings.get_drawing(sim_id)
            drawing_meta = dict(d0.metadata or {})
        except Exception:
            drawing_meta = {}
    if not _owned_hedge_binding_order_ids_match(
        session_doc=session_doc,
        hedge_action=hedge_action,
        order_id=oid,
        line=hedge_line,
        drawing_meta=drawing_meta,
    ):
        return {"ok": False, "skipped": "order_id_binding_mismatch", "order_id": oid}

    if term == "filled":
        exec_status = EXECUTION_STATUS_FILLED
        demote_key = "hedge_fill_demoted"
    else:
        exec_status = "CANCELLED"
        demote_key = "hedge_cancel_demoted"

    hedge_line["exchange_status"] = exec_status
    hedge_line["armed"] = False
    hedge_line[demote_key] = True
    hedge_line.pop("exchange_order_id", None)

    if ws is None:
        return {"ok": True, "preview_only": True, "drawing_id": sim_id, "execution_status": exec_status}
    try:
        d = ws.drawings.get_drawing(sim_id)
        meta = dict(d.metadata or {})
        meta["execution_status"] = exec_status
        meta["exchange_status"] = exec_status
        meta["armed"] = False
        for key in ("hlm_exchange_order_id", "hlm_exchange_trigger_price", "hlm_exchange_order_link_id"):
            meta.pop(key, None)
        trp = ws._trp
        updated = trp["dc_replace"](d, metadata=meta)
        ws.drawings.update_drawing(updated)
        ws.persist_drawings()
        return {"ok": True, "drawing_id": sim_id, "execution_status": exec_status, "hedge_action": hedge_action}
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:160], "drawing_id": sim_id}


def demote_filled_hedge_open_chart_binding(
    *,
    session_doc: dict[str, Any] | None,
    preview: dict[str, Any] | None,
    workspace: Any | None = None,
) -> dict[str, Any]:
    """Filled hedge stop must not remain an active pending chart line."""
    from .hlm_hedge_lifecycle_v1 import HEDGE_FILLED, HEDGE_PARTIALLY_FILLED

    if not preview:
        return {"ok": False, "skipped": "no_preview"}
    hedge_line: dict[str, Any] | None = None
    sim_id = ""
    for line in preview.get("action_lines") or []:
        if str(line.get("hedge_action") or "") == "hedge_open_50":
            hedge_line = line
            sim_id = str(line.get("sim_drawing_id") or "")
            break
    if hedge_line is None:
        return {"ok": False, "skipped": "no_hedge_open_line"}
    lc = dict((session_doc or {}).get("hedge_lifecycle_p1hfg") or {})
    state = str(lc.get("hedge_state") or "")
    if state not in (HEDGE_FILLED, HEDGE_PARTIALLY_FILLED) and not hedge_line.get("hedge_fill_demoted"):
        return {"ok": False, "skipped": "hedge_not_filled", "hedge_state": state}
    hedge_line["exchange_status"] = EXECUTION_STATUS_FILLED
    hedge_line["armed"] = False
    hedge_line["hedge_fill_demoted"] = True
    ws = workspace if workspace is not None else resolve_chart_workspace()
    if ws is None or not sim_id:
        return {"ok": True, "preview_only": True, "drawing_id": sim_id or None}
    try:
        d = ws.drawings.get_drawing(sim_id)
        meta = dict(d.metadata or {})
        meta["execution_status"] = EXECUTION_STATUS_FILLED
        meta["exchange_status"] = EXECUTION_STATUS_FILLED
        meta["armed"] = False
        for key in ("hlm_exchange_order_id", "hlm_exchange_trigger_price", "hlm_exchange_order_link_id"):
            meta.pop(key, None)
        trp = ws._trp
        updated = trp["dc_replace"](d, metadata=meta)
        ws.drawings.update_drawing(updated)
        ws.persist_drawings()
        return {"ok": True, "drawing_id": sim_id, "execution_status": EXECUTION_STATUS_FILLED}
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:160], "drawing_id": sim_id}


def remove_duplicate_draft_hedge_drawings(
    workspace: Any | None,
    *,
    symbol: str,
    bound_drawing_id: str,
    hedge_action: str,
) -> dict[str, Any]:
    """Drop extra SIM DRAFT hlines for the same hedge action after REAL bind."""
    from .hlm_drawing_ownership_v1 import HLM_SIM_OWNER, is_hlm_sim_metadata

    sym = str(symbol or "").upper()
    bound = str(bound_drawing_id or "").strip()
    action = str(hedge_action or "").strip()
    if workspace is None or not bound or not action:
        return {"ok": False, "skipped": "missing_args"}
    removed: list[str] = []
    for drawing in list(workspace.drawings.get_drawings(sym, include_hidden=True)):
        if drawing.drawing_type != "hline":
            continue
        did = str(drawing.drawing_id or "")
        if not did or did == bound:
            continue
        meta = dict(drawing.metadata or {})
        if str(meta.get("hedge_action") or "") != action:
            continue
        status = str(meta.get("exchange_status") or meta.get("execution_status") or EXECUTION_STATUS_DRAFT)
        if status != EXECUTION_STATUS_DRAFT:
            continue
        owner = str(meta.get("owner") or "")
        if owner != HLM_SIM_OWNER and not is_hlm_sim_metadata(meta):
            continue
        workspace.drawings.remove_drawing(did)
        removed.append(did)
    if removed:
        workspace.persist_drawings()
    try:
        from .hlm_execution_trace_v1 import trace_chart_line_canonical

        trace_chart_line_canonical(
            decision="duplicate_draft_hedge_purge",
            drawing_id=bound or None,
            hedge_action=action,
            duplicate_suppressed=bool(removed),
            binding_detail={"removed_drawing_ids": removed},
        )
    except Exception:
        pass
    return {"ok": True, "removed_drawing_ids": removed}


def _sync_drawing_exchange_binding(
    workspace: Any | None,
    *,
    line: dict[str, Any],
    preview: dict[str, Any],
    order_id: str,
    link: str | None,
    trigger: str | None,
    hlm_exit_kind: str | None = None,
) -> dict[str, Any]:
    sim_id = str(line.get("sim_drawing_id") or "")
    sym = str(preview.get("symbol") or "").upper()
    if workspace is None or not sim_id:
        return {"ok": False, "skipped": "no_workspace_or_drawing"}
    try:
        from .hlm_live_preview_sync_v1 import sync_chart_hedge_hline_price
        from .hlm_hedge_schema_v1 import patch_hlm_overlay_payload

        d = workspace.drawings.get_drawing(sim_id)
        # P283_BEGIN
        try:
            from .hlm_execution_trace_obs_v1 import emit_partial_tp_diagnostic
            emit_partial_tp_diagnostic('drawing_before_real_binding', symbol=sym, rows=[{"id": sim_id + ":line", "price": d.price, "metadata": dict(d.metadata or {})}], binding_order_id=order_id, binding_live_line_ref=line.get("live_line_ref"), binding_trigger=trigger)
        except Exception:
            pass  # Passive diagnostics only.
        # P283_END
        if trigger:
            chart_px = Decimal(str(d.price or "0"))
            exch_px = Decimal(str(trigger))
            if chart_px == exch_px:
                drawing_sync = sync_chart_hedge_hline_price(
                    workspace,
                    drawing_id=sim_id,
                    symbol=sym,
                    price_exchange=exch_px,
                )
            else:
                # F15-B: keep prepared chart geometry; authoritative trigger lives in order_map + metadata.
                drawing_sync = {
                    "ok": True,
                    "skipped": "preserve_chart_geometry_for_dual_price",
                    "chart_price": format(chart_px, "f"),
                    "exchange_trigger_price": format(exch_px, "f"),
                }
        else:
            drawing_sync = {"ok": True, "skipped": "no_trigger"}
        meta = dict(d.metadata or {})
        payload: dict[str, Any] = {
            "execution_status": EXECUTION_STATUS_ACTIVE,
            "exchange_status": EXECUTION_STATUS_ACTIVE,
            "armed": True,
            "owner": "HLM_REAL",
            "hlm_exchange_order_id": order_id,
            "hlm_exchange_trigger_price": trigger,
            "hlm_exchange_order_link_id": link or None,
        }
        if hlm_exit_kind:
            payload["hlm_exit_kind"] = hlm_exit_kind
        if line.get("hedge_action"):
            payload["hedge_action"] = str(line.get("hedge_action"))
        if line.get("live_line_ref"):
            payload["live_line_ref"] = str(line.get("live_line_ref"))
        meta.update(patch_hlm_overlay_payload(payload))
        trp = workspace._trp
        updated = trp["dc_replace"](d, metadata=meta)
        workspace.drawings.update_drawing(updated)
        workspace.persist_drawings()
        # P283_BEGIN
        try:
            from .hlm_execution_trace_obs_v1 import emit_partial_tp_diagnostic
            emit_partial_tp_diagnostic('drawing_real_binding_persist_returned', symbol=sym, rows=[{"id": sim_id + ":line", "price": updated.price, "metadata": meta}], binding_order_id=order_id, binding_live_line_ref=line.get("live_line_ref"), binding_trigger=trigger)
        except Exception:
            pass  # Passive diagnostics only.
        # P283_END
        drawing_sync["metadata_updated"] = True
        return drawing_sync
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:160]}


def reconcile_ambiguous_chart_binding(
    order_manager: Any,
    session_doc: dict[str, Any],
    preview: dict[str, Any],
    *,
    live_line_ref: str,
    line: dict[str, Any],
    prep: dict[str, Any],
    workspace: Any | None = None,
    chart_kind: str = KIND_HEDGE_STOP_MARKET,
) -> dict[str, Any]:
    from .hlm_live_hedge_conditional_confirm_v1 import confirm_hedge_stop_market_create

    pending = (session_doc.get("hedge_submit_pending_identity") or {}).get(live_line_ref) or {}
    body = prep.get("body") or {}
    oid = pending.get("order_id") or (session_doc.get("hedge_lifecycle_p1hfg") or {}).get("hedge_order_id")
    link = pending.get("order_link_id") or prep.get("order_link_id")
    conf = confirm_hedge_stop_market_create(
        order_manager,
        symbol=str(preview.get("symbol") or ""),
        order_id=str(oid) if oid else None,
        order_link_id=str(link) if link else None,
        expected_trigger=str(body.get("triggerPrice") or line.get("trigger_price_exchange") or ""),
        expected_qty=str(body.get("qty") or "") or None,
        expected_side=str(body.get("side") or "") or None,
        expected_position_idx=int(body.get("positionIdx") or body.get("position_idx") or 0) or None,
        expected_reduce_only=(
            body.get("reduceOnly") in (True, "true", "True", 1)
            if body.get("side") else None
        ),
        timeout=0.9,
    )
    return bind_chart_line_to_exchange(
        session_doc,
        preview,
        live_line_ref=live_line_ref,
        line=line,
        prep=prep,
        submit_out={"confirm": conf},
        confirm=conf,
        workspace=workspace,
        chart_kind=chart_kind,
    )