"""REAL chart-bound exchange orders — shared lifecycle contract (Long Limit baseline).

Ordertyp-spezifische Ausführung lebt in Execution-Adaptern; Binding/Confirm folgen einem Schema.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_hedge_schema_v1 import EXECUTION_STATUS_ACTIVE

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


def _sync_drawing_exchange_binding(
    workspace: Any | None,
    *,
    line: dict[str, Any],
    preview: dict[str, Any],
    order_id: str,
    link: str | None,
    trigger: str | None,
) -> dict[str, Any]:
    sim_id = str(line.get("sim_drawing_id") or "")
    sym = str(preview.get("symbol") or "").upper()
    if workspace is None or not sim_id:
        return {"ok": False, "skipped": "no_workspace_or_drawing"}
    try:
        from .hlm_live_preview_sync_v1 import sync_chart_hedge_hline_price
        from .hlm_hedge_schema_v1 import patch_hlm_overlay_payload

        if trigger:
            drawing_sync = sync_chart_hedge_hline_price(
                workspace,
                drawing_id=sim_id,
                symbol=sym,
                price_exchange=Decimal(str(trigger)),
            )
        else:
            drawing_sync = {"ok": True, "skipped": "no_trigger"}
        d = workspace.drawings.get_drawing(sim_id)
        meta = dict(d.metadata or {})
        meta.update(
            patch_hlm_overlay_payload(
                {
                    "execution_status": EXECUTION_STATUS_ACTIVE,
                    "armed": True,
                    "owner": "HLM_REAL",
                    "hlm_exchange_order_id": order_id,
                    "hlm_exchange_trigger_price": trigger,
                    "hlm_exchange_order_link_id": link or None,
                }
            )
        )
        trp = workspace._trp
        updated = trp["dc_replace"](d, metadata=meta)
        workspace.drawings.update_drawing(updated)
        workspace.persist_drawings()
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