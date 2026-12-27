"""P1C — SIM chart action lines ↔ LIVE preview consistency (no exchange writes)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from hlm.preview import (
    PREVIEW_ACTION_LINE_EXCLUDED_ACTIONS,
    SYNC_STALE,
    SYNC_SYNCED,
    chart_hline_in_preview_action_lines,
)
from hlm.preview import merge_confirmed_exchange_metadata_on_action_lines as _merge_confirmed_exchange_metadata_modular

from .hlm_instrument_precision_v1 import round_trade_price
from .hlm_live_store_v1 import _utc
from .hlm_live_order_plan_v1 import build_order_plan_rows
from .hlm_live_store_v1 import new_live_line_ref
from .hlm_live_transfer_v1 import collect_sim_hlines
from .hlm_preview_runtime_shim_v1 import _wire_preview_runtime_ports

_wire_preview_runtime_ports()


def _active_hedge_setup_id(preview: dict[str, Any] | None, *, symbol: str) -> str | None:
    from .hlm_setup_lane_v1 import active_setup_id_for_live_lane

    live = active_setup_id_for_live_lane(preview, symbol=symbol)
    return live or None


def _active_sim_hedge_setup_id(preview: dict[str, Any] | None, *, symbol: str) -> str | None:
    if preview:
        raw = str(preview.get("hedge_setup_id") or "").strip()
        if raw:
            from .hlm_setup_lane_v1 import sim_chart_setup_id

            return sim_chart_setup_id(raw)
    from .hlm_setup_registry_v1 import setup_id_for_symbol

    return setup_id_for_symbol(symbol.upper())


def _load_real_session_doc_for_preview(preview: dict[str, Any] | None, *, symbol: str) -> dict[str, Any] | None:
    if not preview:
        return None
    sym = str(symbol or preview.get("symbol") or "").upper()
    sid = str(preview.get("live_setup_id") or "").strip()
    if not sym or not sid:
        return None
    try:
        from .hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir

        return load_real_session(sym, sid, root=resolve_real_exec_dir())
    except Exception:
        return None


def _merge_confirmed_exchange_metadata_on_action_lines_legacy(
    lines: list[dict[str, Any]],
    *,
    preview: dict[str, Any] | None,
    symbol: str,
    session_doc: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    sess = session_doc if session_doc is not None else _load_real_session_doc_for_preview(preview, symbol=symbol)
    return _merge_confirmed_exchange_metadata_modular(
        lines,
        preview=preview,
        symbol=symbol,
        session_doc=sess,
    )


# Backward-compatible name when callers omit session_doc (loads REAL session read-only).
merge_confirmed_exchange_metadata_on_action_lines = _merge_confirmed_exchange_metadata_on_action_lines_legacy


def resolve_authoritative_action_line_trigger(
    chart_session: Any | None,
    *,
    symbol: str,
    line: dict[str, Any],
) -> dict[str, Any]:
    """Latest tick-rounded chart drawing price for exchange submit authority (not stale preview line)."""
    sym = str(symbol or "").upper()
    preview_ex_s = str(line.get("trigger_price_exchange") or "").strip()
    preview_raw_s = str(line.get("trigger_price_raw") or "").strip()
    sim_id = str(line.get("sim_drawing_id") or "").strip()
    result: dict[str, Any] = {
        "ok": bool(preview_ex_s),
        "trigger_price_exchange": preview_ex_s or "0",
        "trigger_price_raw": preview_raw_s or preview_ex_s,
        "source": "preview_action_line",
        "drawing_id": sim_id or None,
        "preview_stale": False,
        "hedge_action": str(line.get("hedge_action") or ""),
    }
    if chart_session is None or not sim_id:
        return result
    try:
        d = chart_session.drawings.get_drawing(sim_id)
        px_raw = Decimal(str(d.price))
        px_ex = round_trade_price(sym, px_raw)
        ex_fmt = format(px_ex, "f")
        raw_fmt = format(px_raw, "f")
        preview_stale = bool(preview_ex_s and Decimal(preview_ex_s) != px_ex)
        if preview_stale:
            try:
                from .hlm_execution_trace_v1 import trace_chart_line_canonical

                trace_chart_line_canonical(
                    decision="authoritative_price_from_chart",
                    drawing_id=sim_id,
                    hedge_action=result["hedge_action"] or None,
                    symbol=sym,
                    binding_detail={
                        "preview_trigger_price_exchange": preview_ex_s,
                        "chart_trigger_price_exchange": ex_fmt,
                        "preview_trigger_price_raw": preview_raw_s or None,
                        "chart_trigger_price_raw": raw_fmt,
                        "preview_stale": True,
                    },
                )
            except Exception:
                pass
        result.update(
            {
                "ok": px_ex > 0,
                "trigger_price_exchange": ex_fmt,
                "trigger_price_raw": raw_fmt,
                "source": "live_chart_drawing",
                "preview_stale": preview_stale,
            }
        )
        return result
    except Exception as exc:
        result["chart_resolve_error"] = str(exc)[:160]
        return result


def apply_authoritative_trigger_to_action_line(line: dict[str, Any], auth: dict[str, Any]) -> None:
    if not line or not auth.get("ok"):
        return
    line["trigger_price_exchange"] = auth["trigger_price_exchange"]
    if auth.get("trigger_price_raw"):
        line["trigger_price_raw"] = auth["trigger_price_raw"]
    if auth.get("preview_stale"):
        line["authoritative_price_source"] = str(auth.get("source") or "live_chart_drawing")


def _live_line_ref_for_action(
    existing_preview: dict[str, Any] | None,
    hedge_action: str,
    *,
    sim_drawing_id: str,
) -> str:
    if existing_preview:
        for row in existing_preview.get("action_lines") or []:
            if str(row.get("sim_drawing_id") or "") == sim_drawing_id and row.get("live_line_ref"):
                return str(row["live_line_ref"])
        matches = [
            row
            for row in existing_preview.get("action_lines") or []
            if str(row.get("hedge_action") or "") == hedge_action and row.get("live_line_ref")
        ]
        if len(matches) == 1:
            return str(matches[0]["live_line_ref"])
    return new_live_line_ref()


def build_action_lines_from_chart(
    session: Any,
    *,
    symbol: str,
    existing_preview: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Current SIM hedge hlines as LIVE preview action_lines (preserve live_line_ref by hedge_action)."""
    sym = symbol.upper()
    setup = _active_hedge_setup_id(existing_preview, symbol=sym)
    lines_raw = collect_sim_hlines(session, sym, active_setup_id=setup)
    out: list[dict[str, Any]] = []
    for row in lines_raw:
        if not chart_hline_in_preview_action_lines(str(row.get("hedge_action") or "")):
            continue
        px_raw = row.get("price")
        if px_raw is None:
            continue
        px_ex = round_trade_price(sym, Decimal(str(px_raw)))
        sid = str(row.get("sim_drawing_id") or "")
        out.append(
            {
                "live_line_ref": _live_line_ref_for_action(
                    existing_preview,
                    str(row["hedge_action"]),
                    sim_drawing_id=sid,
                ),
                "sim_drawing_id": row["sim_drawing_id"],
                "hedge_action": row["hedge_action"],
                "trigger_direction": row["trigger_direction"],
                "trigger_price_raw": format(Decimal(str(px_raw)), "f"),
                "trigger_price_exchange": format(px_ex, "f"),
                "hlm_repeat_pair": row["hlm_repeat_pair"],
                "ownership": "HLM_LIVE_PREVIEW",
            }
        )
    sess_doc = _load_real_session_doc_for_preview(existing_preview, symbol=sym)
    active_real = bool(
        sess_doc
        and (
            sess_doc.get("real_session_active")
            or sess_doc.get("pending_entry_session_active")
        )
    )
    if active_real:
        from .hlm_hedge_lifecycle_v1 import HEDGE_FILLED, HEDGE_PARTIALLY_FILLED
        from .hlm_hedge_schema_v1 import EXECUTION_STATUS_FILLED
        from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF

        omap = dict(sess_doc.get("order_map") or {})
        lc = dict(sess_doc.get("hedge_lifecycle_p1hfg") or {})
        present_refs = {str(r.get("live_line_ref") or "") for r in out if str(r.get("live_line_ref") or "")}
        for prior in (existing_preview or {}).get("action_lines") or []:
            if not isinstance(prior, dict):
                continue
            ref = str(prior.get("live_line_ref") or "")
            action = str(prior.get("hedge_action") or "")
            if not ref or ref == LIVE_ENTRY_REF or ref in present_refs:
                continue
            if not chart_hline_in_preview_action_lines(action):
                continue
            mapped = dict(omap.get(ref) or {})
            oid = str(mapped.get("order_id") or prior.get("exchange_order_id") or "").strip()
            hedge_filled = action == "hedge_open_50" and (
                str(lc.get("hedge_state") or "") in (HEDGE_FILLED, HEDGE_PARTIALLY_FILLED)
                or str(prior.get("exchange_status") or "") == EXECUTION_STATUS_FILLED
                or prior.get("hedge_fill_demoted")
            )
            if not oid and not hedge_filled:
                continue
            kept = dict(prior)
            out.append(kept)
            present_refs.add(ref)
            try:
                from .hlm_execution_trace_v1 import trace_chart_line_canonical

                trace_chart_line_canonical(
                    decision="preview_preserve_real_line_off_chart",
                    drawing_id=str(mapped.get("drawing_id") or prior.get("sim_drawing_id") or "") or None,
                    order_id=oid or None,
                    hedge_action=action,
                    representation="preview_action_line",
                    symbol=sym,
                    live_setup_id=str((existing_preview or {}).get("live_setup_id") or sess_doc.get("live_setup_id") or "")
                    or None,
                )
            except Exception:
                pass
    if active_real:
        present_sim = {str(r.get("sim_drawing_id") or "") for r in out if str(r.get("sim_drawing_id") or "")}
        for prior in (existing_preview or {}).get("action_lines") or []:
            if not isinstance(prior, dict):
                continue
            sid = str(prior.get("sim_drawing_id") or "")
            action = str(prior.get("hedge_action") or "")
            if not sid or sid in present_sim or not chart_hline_in_preview_action_lines(action):
                continue
            try:
                d = session.drawings.get_drawing(sid)
            except Exception:
                d = None
            if d is None or str(d.symbol or "").upper() != sym:
                continue
            meta = dict(d.metadata or {})
            from .hlm_hedge_schema_v1 import is_hedge_hline_metadata

            if not is_hedge_hline_metadata(meta) or str(meta.get("hedge_action") or "") != action:
                continue
            out.append(dict(prior))
            present_sim.add(sid)
    if not active_real:
        by_action: dict[str, dict[str, Any]] = {}
        for row in out:
            act = str(row.get("hedge_action") or "")
            if act:
                by_action[act] = row
        out = list(by_action.values())
    out.sort(key=lambda r: (str(r.get("hedge_action") or ""), str(r.get("sim_drawing_id") or "")))
    return merge_confirmed_exchange_metadata_on_action_lines(
        out,
        preview=existing_preview,
        symbol=sym,
        session_doc=sess_doc if active_real else None,
    )


def chart_hedge_action_line_count(
    session: Any,
    symbol: str,
    *,
    preview: dict[str, Any] | None = None,
) -> int:
    sym = str(symbol or "").upper()
    setup = _active_hedge_setup_id(preview, symbol=sym)
    rows = collect_sim_hlines(session, sym, active_setup_id=setup)
    return sum(
        1
        for row in rows
        if chart_hline_in_preview_action_lines(str(row.get("hedge_action") or ""))
    )


def live_prepare_requires_full_transfer(
    session: Any,
    existing: dict[str, Any] | None,
    body: dict[str, Any],
    *,
    symbol: str,
) -> bool:
    """Baseline transfer for structural setup changes; scalar patch when chart↔preview bindings match."""
    if body.get("force_refresh") is True:
        return True
    if not existing:
        return True
    from .hlm_direction_config_v1 import (
        parse_requested_primary_side,
        primary_side_from_preview,
    )

    requested_side, direction_errors = parse_requested_primary_side(
        body, existing=existing, allow_pre_start_change=True
    )
    if not direction_errors and requested_side != primary_side_from_preview(existing):
        return True
    sym = str(symbol or "").upper()
    from .hlm_live_entry_preparation_v1 import is_entry_only_preview

    chart_n = chart_hedge_action_line_count(session, sym, preview=existing)
    if is_entry_only_preview(existing) and chart_n > 0:
        return True
    sim_fp = sim_action_line_fingerprint(session, sym, preview=existing)
    prev_fp = preview_action_line_fingerprint(existing)
    if sim_fp != prev_fp:
        return True
    return False


def _promote_entry_only_when_chart_has_hedge_lines(
    session: Any,
    preview: dict[str, Any],
    *,
    symbol: str,
) -> bool:
    from .hlm_live_entry_preparation_v1 import is_entry_only_preview, resolve_preparation_mode

    if not is_entry_only_preview(preview):
        return False
    sym = str(symbol or "").upper()
    chart_n = chart_hedge_action_line_count(session, sym, preview=preview)
    if chart_n <= 0:
        return False
    mode = resolve_preparation_mode({}, chart_hedge_line_count=chart_n)
    strat = dict(preview.get("strategy") or {})
    if str(strat.get("preparation_mode") or "") == mode:
        return False
    strat["preparation_mode"] = mode
    preview["strategy"] = strat
    preview["revision"] = int(preview.get("revision") or 0) + 1
    preview["exchange_writes"] = 0
    return True


def _fingerprint_action_lines(lines: list[dict[str, Any]], *, symbol: str) -> list[dict[str, Any]]:
    sym = symbol.upper()
    fp: list[dict[str, Any]] = []
    for line in lines:
        fp.append(
            {
                "hedge_action": str(line.get("hedge_action") or ""),
                "sim_drawing_id": str(line.get("sim_drawing_id") or ""),
                "trigger_price_exchange": _exchange_px(sym, line.get("trigger_price_exchange") or line.get("trigger_price_raw")),
                "trigger_direction": str(line.get("trigger_direction") or ""),
                "live_line_ref": str(line.get("live_line_ref") or ""),
            }
        )
    fp.sort(key=lambda r: (r["hedge_action"], r["sim_drawing_id"]))
    return fp


def rebind_preview_action_lines_from_chart(session: Any, preview: dict[str, Any], *, symbol: str) -> bool:
    """Sync preview action_lines from chart; bump revision when they change."""
    from .hlm_live_entry_preparation_v1 import is_entry_only_preview
    from .hlm_live_real_sync_isolation_v1 import preparation_chart_rebind_forbidden
    from .hlm_live_real_start_state_v1 import normalize_pre_start_preview_before_rebind

    sym = symbol.upper()
    if preparation_chart_rebind_forbidden(preview, symbol=sym):
        return False
    normalize_pre_start_preview_before_rebind(session, preview, symbol=sym)
    sync_initial_tp_strategy_from_chart(session, preview, symbol=sym)
    _promote_entry_only_when_chart_has_hedge_lines(session, preview, symbol=sym)
    if is_entry_only_preview(preview):
        if chart_hedge_action_line_count(session, sym, preview=preview) > 0:
            return False
        if list(preview.get("action_lines") or []):
            preview["action_lines"] = []
            preview["revision"] = int(preview.get("revision") or 0) + 1
            preview["exchange_writes"] = 0
            strat = preview.get("strategy") or {}
            try:
                q0 = Decimal(str(strat.get("planned_long_qty") or "0"))
            except Exception:
                q0 = Decimal("0")
            if q0 > 0:
                preview["order_plan"] = build_order_plan_rows(action_lines=[], planned_long_qty=q0)
            return True
        return False
    new_lines = build_action_lines_from_chart(session, symbol=sym, existing_preview=preview)
    old_fp = _fingerprint_action_lines(list(preview.get("action_lines") or []), symbol=sym)
    new_fp = _fingerprint_action_lines(new_lines, symbol=sym)
    if old_fp == new_fp:
        return False
    preview["action_lines"] = new_lines
    preview["revision"] = int(preview.get("revision") or 0) + 1
    preview["exchange_writes"] = 0
    strat = preview.get("strategy") or {}
    try:
        q0 = Decimal(str(strat.get("planned_long_qty") or "0"))
    except Exception:
        q0 = Decimal("0")
    if q0 > 0:
        preview["order_plan"] = build_order_plan_rows(action_lines=new_lines, planned_long_qty=q0)
    return True


def sync_preview_strategy_limit_from_prepared_bundle(
    preview: dict[str, Any],
    *,
    symbol: str,
    hedge_setup_id: str | None = None,
    bump_revision: bool = True,
) -> bool:
    """SIM lab pending_entry → preview limit (skipped when REAL operator already set limit)."""
    if not preview:
        return False
    from .hlm_live_real_sync_isolation_v1 import active_real_sync_locked

    sym0 = str(symbol or preview.get("symbol") or "").upper()
    if active_real_sync_locked(preview, symbol=sym0):
        return False
    strat = dict(preview.get("strategy") or {})
    if str(strat.get("entry_type") or "Market").lower() != "limit":
        return False
    if strat.get("limit_price") not in (None, ""):
        return False
    if str(strat.get("limit_price_source") or "") == "real_operator":
        return False
    sym = str(symbol or preview.get("symbol") or "").upper()
    if not sym:
        return False
    try:
        from .hlm_manual_sim_lab_v1 import load_bundle
        from .hlm_setup_registry_v1 import setup_id_for_symbol

        setup = str(hedge_setup_id or preview.get("hedge_setup_id") or setup_id_for_symbol(sym) or "")
        setup = setup.replace("-live", "")
        bundle = load_bundle(symbol=sym, hedge_setup_id=setup)
        pe = bundle.pending_entry if bundle else None
        if pe and pe.get("limit_price"):
            strat["limit_price"] = str(pe["limit_price"])
            preview["strategy"] = strat
            if bump_revision:
                preview["revision"] = int(preview.get("revision") or 0) + 1
            return True
    except Exception:
        return False
    return False


def strategy_fields_from_prepare_body(body: dict[str, Any], *, existing: dict[str, Any] | None) -> dict[str, Any]:
    """Normalize entry fields from LIVE prepare body."""
    entry_type = str(body.get("entry_type") or (existing or {}).get("strategy", {}).get("entry_type") or "Market").strip()
    limit_px = body.get("limit_price")
    if limit_px is None and existing:
        limit_px = (existing.get("strategy") or {}).get("limit_price")
    if str(entry_type).lower() != "limit":
        limit_px = None
    planned = body.get("planned_long_qty")
    if planned is None and existing:
        planned = (existing.get("strategy") or {}).get("planned_long_qty")
    offset = body.get("close_rest_offset_pct")
    if offset is None and "close_rest_offset_pct" not in body and existing:
        offset = (existing.get("strategy") or {}).get("close_rest_offset_pct")
    return {
        "entry_type": entry_type,
        "limit_price": str(limit_px) if limit_px is not None else None,
        "planned_long_qty": str(planned) if planned is not None else None,
        "close_rest_offset_pct": str(offset).strip() if offset is not None and str(offset).strip() != "" else None,
    }


def prepare_strategy_differs(preview: dict[str, Any], body: dict[str, Any]) -> bool:
    from .hlm_direction_config_v1 import (
        parse_requested_primary_side,
        primary_side_from_preview,
    )

    requested_side, direction_errors = parse_requested_primary_side(
        body, existing=preview, allow_pre_start_change=True
    )
    if not direction_errors and requested_side != primary_side_from_preview(preview):
        return True
    want = strategy_fields_from_prepare_body(body, existing=preview)
    strat = preview.get("strategy") or {}
    if want.get("planned_long_qty") is not None and str(strat.get("planned_long_qty") or "") != str(want["planned_long_qty"]):
        return True
    if str(strat.get("entry_type") or "Market") != str(want.get("entry_type") or "Market"):
        return True
    old_lim = strat.get("limit_price")
    new_lim = want.get("limit_price")
    if str(old_lim or "") != str(new_lim or ""):
        return True
    if str(strat.get("close_rest_offset_pct") or "") != str(want.get("close_rest_offset_pct") or ""):
        return True
    return False


def apply_prepare_strategy_to_preview(
    preview: dict[str, Any],
    body: dict[str, Any],
    *,
    session: Any | None = None,
) -> bool:
    """Apply entry qty/type/limit from prepare body; returns True if preview strategy changed."""
    from .hlm_live_entry_preparation_v1 import resolve_preparation_mode
    from .hlm_live_transfer_v1 import collect_sim_hlines

    want = strategy_fields_from_prepare_body(body, existing=preview)
    strat = dict(preview.get("strategy") or {})
    changed = False
    sym = str(preview.get("symbol") or "").upper()
    if sym and body.get("limit_price") is not None and want.get("limit_price") not in (None, ""):
        try:
            want["limit_price"] = format(round_trade_price(sym, Decimal(str(want["limit_price"]))), "f")
        except Exception:
            pass
    if body.get("use_sim_pending_entry_limit") is True and want.get("limit_price") is None:
        try:
            from .hlm_manual_sim_lab_v1 import ensure_bundle
            from .hlm_setup_registry_v1 import setup_id_for_symbol

            base_setup = str(preview.get("hedge_setup_id") or setup_id_for_symbol(sym) or "")
            bundle = ensure_bundle(symbol=sym, hedge_setup_id=base_setup.replace("-live", ""))
            pe = bundle.pending_entry if bundle else None
            if pe and pe.get("limit_price"):
                want["limit_price"] = str(pe["limit_price"])
        except Exception:
            pass
    if session is not None:
        setup = _active_hedge_setup_id(preview, symbol=sym)
        mode = resolve_preparation_mode(
            body,
            chart_hedge_line_count=len(collect_sim_hlines(session, sym, active_setup_id=setup)),
        )
        if str(strat.get("preparation_mode") or "") != mode:
            strat["preparation_mode"] = mode
            changed = True
    if want.get("planned_long_qty") is not None and str(strat.get("planned_long_qty") or "") != str(want["planned_long_qty"]):
        strat["planned_long_qty"] = str(want["planned_long_qty"])
        changed = True
        try:
            q0 = Decimal(str(want["planned_long_qty"]))
            if q0 > 0:
                preview["order_plan"] = build_order_plan_rows(
                    action_lines=list(preview.get("action_lines") or []),
                    planned_long_qty=q0,
                )
        except Exception:
            pass
    if str(strat.get("entry_type") or "Market") != str(want.get("entry_type") or "Market"):
        strat["entry_type"] = str(want.get("entry_type") or "Market")
        changed = True
    old_lim = strat.get("limit_price")
    new_lim = want.get("limit_price")
    if str(old_lim or "") != str(new_lim or ""):
        strat["limit_price"] = new_lim
        if body.get("limit_price") is not None:
            strat["limit_price_source"] = "real_operator"
        changed = True
    if "close_rest_offset_pct" in body or want.get("close_rest_offset_pct") is not None:
        new_off = want.get("close_rest_offset_pct")
        if str(strat.get("close_rest_offset_pct") or "") != str(new_off or ""):
            if new_off is None:
                strat.pop("close_rest_offset_pct", None)
            else:
                from .hlm_live_close_rest_offset_v1 import parse_close_rest_offset_percent

                parsed = parse_close_rest_offset_percent(str(new_off))
                if parsed.get("ok"):
                    strat["close_rest_offset_pct"] = str(parsed.get("display"))
                else:
                    strat["close_rest_offset_pct"] = str(new_off).strip()
            changed = True
    preview["strategy"] = strat
    if sync_preview_strategy_limit_from_prepared_bundle(
        preview, symbol=sym, bump_revision=False
    ):
        changed = True
        strat = dict(preview.get("strategy") or {})
        preview["strategy"] = strat
    if not changed:
        return False
    from .hlm_v2_chart_line_dashboard_integration_v1 import (
        dashboard_chart_api_integration_enabled,
        stamp_close_rest_signed_v2_on_strategy,
    )

    if dashboard_chart_api_integration_enabled():
        stamp_close_rest_signed_v2_on_strategy(strat)
    preview["strategy"] = strat
    preview["revision"] = int(preview.get("revision") or 0) + 1
    preview["exchange_writes"] = 0
    if body.get("sync_sim_pending_entry") is True:
        from .hlm_live_real_sync_isolation_v1 import active_real_sync_locked

        sym_lock = str(preview.get("symbol") or "").upper()
        if not active_real_sync_locked(preview, symbol=sym_lock):
            sync_sim_lab_pending_entry_from_strategy(preview)
    return True


def sync_sim_lab_pending_entry_from_strategy(preview: dict[str, Any]) -> bool:
    """Keep SIM lab pending_entry qty/limit aligned with LIVE preview strategy (prepare path)."""
    strat = preview.get("strategy") or {}
    sym = str(preview.get("symbol") or "").upper()
    setup = str(preview.get("hedge_setup_id") or "").replace("-live", "")
    if not sym or not setup:
        return False
    try:
        q0 = Decimal(str(strat.get("planned_long_qty") or "0"))
    except Exception:
        return False
    if q0 <= 0:
        return False
    try:
        from .hlm_manual_sim_lab_v1 import ensure_bundle, estimate_entry, save_bundle

        bundle = ensure_bundle(symbol=sym, hedge_setup_id=setup)
        if not bundle or not bundle.pending_entry:
            return False
        pe = dict(bundle.pending_entry)
        pe["qty"] = format(q0, "f")
        entry_type = str(strat.get("entry_type") or pe.get("order_type") or "Market")
        pe["order_type"] = entry_type
        limit_raw = strat.get("limit_price")
        if str(entry_type).lower() == "limit" and limit_raw not in (None, ""):
            px = Decimal(str(limit_raw))
            est = estimate_entry(symbol=sym, qty=q0, price=px)
            px = Decimal(str(est["order_price"]))
            pe["limit_price"] = format(px, "f")
            pe["assumed_fill_price"] = format(px, "f")
            pe["input_price"] = est["input_price"]
            pe["price_normalized"] = est["price_normalized"]
            pe["estimated_notional"] = est["estimated_notional"]
            pe["estimated_fee"] = est["estimated_fee"]
            pe["fee_note"] = est["fee_note"]
        bundle.pending_entry = pe
        save_bundle(bundle)
        return True
    except Exception:
        return False


def apply_initial_long_tp_drag_to_preview(
    preview: dict[str, Any],
    *,
    price_exchange: Decimal,
    price_raw: Decimal,
    persist_exit_state: bool = True,
) -> dict[str, Any]:
    """Update strategy.initial_long_tp_price (not action_lines)."""
    sym = str(preview.get("symbol") or "").upper()
    strat = dict(preview.get("strategy") or {})
    strat["initial_long_tp_price"] = format(price_exchange, "f")
    preview["strategy"] = strat
    preview["revision"] = int(preview.get("revision") or 0) + 1
    preview["exchange_writes"] = 0
    setup = str(preview.get("hedge_setup_id") or "").replace("-live", "")
    if setup and persist_exit_state:
        from .hlm_exit_phase_v1 import persist_initial_long_tp

        persist_initial_long_tp(hedge_setup_id=setup, symbol=sym, price=price_exchange)
    return {
        "hedge_action": "initial_long_tp",
        "trigger_price_exchange": format(price_exchange, "f"),
        "trigger_price_raw": format(price_raw, "f"),
        "trigger_direction": "up",
    }


def apply_initial_short_tp_drag_to_preview(
    preview: dict[str, Any],
    *,
    price_exchange: Decimal,
    price_raw: Decimal,
    persist_exit_state: bool = True,
) -> dict[str, Any]:
    """Update strategy.initial_short_tp_price (not action_lines)."""
    sym = str(preview.get("symbol") or "").upper()
    strat = dict(preview.get("strategy") or {})
    strat["initial_short_tp_price"] = format(price_exchange, "f")
    preview["strategy"] = strat
    preview["revision"] = int(preview.get("revision") or 0) + 1
    preview["exchange_writes"] = 0
    setup = str(preview.get("hedge_setup_id") or "").replace("-live", "")
    if setup and persist_exit_state:
        from .hlm_exit_phase_v1 import persist_initial_short_tp

        persist_initial_short_tp(hedge_setup_id=setup, symbol=sym, price=price_exchange)
    return {
        "hedge_action": "initial_short_tp",
        "trigger_price_exchange": format(price_exchange, "f"),
        "trigger_price_raw": format(price_raw, "f"),
        "trigger_direction": "down",
    }


def _line_key(row: dict[str, Any]) -> str:
    return str(row.get("hedge_action") or "")


def _exchange_px(symbol: str, price: float | Decimal | str | None) -> str | None:
    if price is None:
        return None
    try:
        return format(round_trade_price(symbol.upper(), Decimal(str(price))), "f")
    except Exception:
        return None


def sim_action_line_fingerprint(session: Any, symbol: str, *, preview: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Current hedge hlines from chart (SIM owner), exchange-rounded prices."""
    sym = symbol.upper()
    setup = _active_hedge_setup_id(preview, symbol=sym)
    rows = collect_sim_hlines(session, sym, active_setup_id=setup)
    out: list[dict[str, Any]] = []
    for row in rows:
        if not chart_hline_in_preview_action_lines(str(row.get("hedge_action") or "")):
            continue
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


def sync_initial_tp_strategy_from_chart(
    session: Any, preview: dict[str, Any], *, symbol: str
) -> dict[str, Any]:
    from hlm.core.direction.profile import profile_for_side

    from .hlm_direction_config_v1 import primary_side_from_preview
    from .hlm_live_initial_long_tp_authority_v1 import apply_authoritative_initial_tp_to_preview

    prof = profile_for_side(primary_side_from_preview(preview))
    return apply_authoritative_initial_tp_to_preview(session, preview, symbol=symbol, profile=prof)


def sync_initial_long_tp_strategy_from_chart(
    session: Any, preview: dict[str, Any], *, symbol: str
) -> dict[str, Any]:
    from .hlm_live_initial_long_tp_authority_v1 import apply_authoritative_initial_long_tp_to_preview

    return apply_authoritative_initial_long_tp_to_preview(session, preview, symbol=symbol)


def sync_initial_short_tp_strategy_from_chart(
    session: Any, preview: dict[str, Any], *, symbol: str
) -> dict[str, Any]:
    from .hlm_live_initial_long_tp_authority_v1 import apply_authoritative_initial_short_tp_to_preview

    return apply_authoritative_initial_short_tp_to_preview(session, preview, symbol=symbol)


def assess_preview_sync(session: Any, preview: dict[str, Any], *, symbol: str) -> dict[str, Any]:
    """Compare preview action_lines to current SIM hedge hlines."""
    from .hlm_live_entry_preparation_v1 import is_entry_only_preview
    from .hlm_live_real_start_state_v1 import assess_pre_start_configuration_sync, pre_start_configuration_active

    sym = symbol.upper()
    if pre_start_configuration_active(preview, symbol=sym):
        return assess_pre_start_configuration_sync(session, preview, symbol=sym)
    itp = sync_initial_tp_strategy_from_chart(session, preview, symbol=sym)
    if itp.get("ok") is False:
        return {
            "status": SYNC_STALE,
            "reasons": [str(itp.get("error") or "initial_tp_authority_failed")],
            "checked_at": _utc(),
            "initial_tp_authority": itp,
        }
    sim_lines = sim_action_line_fingerprint(session, sym, preview=preview)
    prev_lines = preview_action_line_fingerprint(preview)
    if is_entry_only_preview(preview):
        reasons_eo: list[str] = []
        if prev_lines:
            reasons_eo.append("entry_only_preview_has_stale_action_lines")
        if sim_lines and not prev_lines:
            reasons_eo.append("entry_only_chart_hedge_lines_not_bound")
        status_eo = SYNC_SYNCED if not reasons_eo else SYNC_STALE
        return {
            "status": status_eo,
            "reasons": reasons_eo,
            "checked_at": _utc(),
            "sim_fingerprint": sim_lines,
            "preview_fingerprint": prev_lines,
            "missing_sim_drawing_ids": [],
            "chart_only_sim_drawing_ids": [r["sim_drawing_id"] for r in sim_lines if r.get("sim_drawing_id")],
            "entry_only_sync": True,
        }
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
    state: dict[str, Any] = {
        "status": assessment.get("status"),
        "reasons": list(assessment.get("reasons") or []),
        "checked_at": assessment.get("checked_at"),
        "missing_sim_drawing_ids": list(assessment.get("missing_sim_drawing_ids") or []),
    }
    if assessment.get("pre_start_real_sync"):
        state["pre_start_real_sync"] = True
    preview["sync_state"] = state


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


def _preview_line_for_ref(preview: dict[str, Any] | None, live_line_ref: str) -> dict[str, Any] | None:
    if not preview or not live_line_ref:
        return None
    for row in preview.get("action_lines") or []:
        if str(row.get("live_line_ref") or "") == str(live_line_ref):
            return row
    return None


def persist_confirmed_initial_long_tp_to_preview_and_chart(
    *,
    session_doc: dict[str, Any],
    preview: dict[str, Any],
    workspace: Any | None = None,
    preview_root: Any | None = None,
    confirmed_price: Any | None = None,
) -> dict[str, Any]:
    """After confirmed INITIAL_LONG_TP_SYNC — preview + chart hline follow exit leg authority."""
    from .hlm_live_real_exit_lifecycle_v1 import direction_profile_for_real

    profile = direction_profile_for_real(session_doc, preview)
    leg_key = profile.initial_tp_exit_leg_key
    hedge_action = profile.initial_tp_hedge_action
    strat_key = profile.initial_tp_strategy_price_key
    if session_doc.get("dynamic_exits_armed") or session_doc.get("setup_completed"):
        return {"ok": False, "skipped": "ownership_retired"}
    leg = (session_doc.get("exit_legs") or {}).get(leg_key) or {}
    from .hlm_live_real_exit_leg_v1 import leg_is_exchange_confirmed
    from .hlm_instrument_precision_v1 import format_trade_price, round_trade_price

    px_raw = confirmed_price
    if px_raw in (None, ""):
        if not leg_is_exchange_confirmed(leg):
            return {"ok": False, "skipped": f"{leg_key}_not_confirmed"}
        px_raw = leg.get("exchange_confirmed_price") or leg.get("confirmed_price")
    if px_raw in (None, ""):
        return {"ok": False, "skipped": "no_confirmed_price"}
    sym = str(preview.get("symbol") or session_doc.get("symbol") or "").upper()
    px = round_trade_price(sym, Decimal(str(px_raw)))
    px_s = format_trade_price(sym, px)
    drawing_id = ""
    clu = dict(preview.get("chart_line_unified") or {})
    if str(clu.get("hedge_action") or "") == hedge_action:
        drawing_id = str(clu.get("drawing_id") or "")
    if not drawing_id and workspace is not None:
        from .hlm_live_initial_long_tp_authority_v1 import (
            resolve_initial_long_tp_from_chart,
            resolve_initial_short_tp_from_chart,
        )

        base = str(preview.get("hedge_setup_id") or "").replace("-live", "")
        if profile.is_short_primary():
            resolved = resolve_initial_short_tp_from_chart(
                workspace,
                symbol=sym,
                hedge_setup_id=base or None,
                preview=preview,
                session_doc=session_doc,
            )
        else:
            resolved = resolve_initial_long_tp_from_chart(
                workspace,
                symbol=sym,
                hedge_setup_id=base or None,
                preview=preview,
                session_doc=session_doc,
            )
        if resolved.get("ok") and resolved.get("drawing_id"):
            drawing_id = str(resolved["drawing_id"])
    if not drawing_id:
        return {"ok": False, "skipped": "no_drawing_id"}
    strat = dict(preview.get("strategy") or {})
    strat[strat_key] = px_s
    strat["exit_phase"] = "initial"
    clu["hedge_action"] = hedge_action
    clu["drawing_id"] = drawing_id
    clu["trigger_price_exchange"] = px_s
    projection_changed = (
        strat != (preview.get("strategy") or {})
        or clu != (preview.get("chart_line_unified") or {})
    )
    preview["strategy"] = strat
    preview["chart_line_unified"] = clu
    if projection_changed:
        preview["revision"] = int(preview.get("revision") or 0) + 1
    from .hlm_live_store_v1 import resolve_live_preview_dir, save_preview

    save_preview(preview, root=preview_root if preview_root is not None else resolve_live_preview_dir())
    drawing_sync: dict[str, Any] = {"ok": False, "skipped": "no_workspace"}
    if workspace is not None:
        d = workspace.drawings.get_drawing(drawing_id)
        if d is not None:
            cur = round_trade_price(sym, Decimal(str(d.price or "0")))
            if cur != px:
                drawing_sync = sync_chart_hedge_hline_price(
                    workspace,
                    drawing_id=drawing_id,
                    symbol=sym,
                    price_exchange=px,
                )
            else:
                drawing_sync = {"ok": True, "skipped": "already_aligned", "drawing_id": drawing_id}
    return {
        "ok": True,
        "drawing_id": drawing_id,
        "confirmed_price_exchange": px_s,
        "drawing_sync": drawing_sync,
    }


def sync_confirmed_dynamic_exit_prices_to_strategy(
    preview: dict[str, Any],
    session_doc: dict[str, Any],
) -> dict[str, Any]:
    """Project confirmed profile dynamic exit legs into preview strategy (authority follow)."""
    if not session_doc.get("dynamic_exits_armed"):
        return {"ok": False, "skipped": "not_dynamic"}
    from .hlm_live_real_exit_lifecycle_v1 import direction_profile_for_real
    from .hlm_live_real_be_exit_overlay_v1 import confirmed_exit_price
    from .hlm_direction_config_v1 import dynamic_be_exit_mapping_for_preview

    profile = direction_profile_for_real(session_doc, preview)
    mapping = dynamic_be_exit_mapping_for_preview(preview)
    tp_leg = str(mapping["primary_tp_exit_leg"])
    sl_leg = str(mapping["hedge_sl_exit_leg"])
    tp_px = confirmed_exit_price(session_doc, tp_leg)
    sl_px = confirmed_exit_price(session_doc, sl_leg)
    if tp_px is None and sl_px is None:
        return {"ok": False, "skipped": "no_confirmed_legs"}
    strat = dict(preview.get("strategy") or {})
    if tp_px is not None:
        strat[str(mapping["primary_tp_price_key"])] = tp_px
    if sl_px is not None:
        strat[str(mapping["hedge_sl_price_key"])] = sl_px
    strat["exit_phase"] = "dynamic"
    strat["primary_side"] = profile.primary_position_side
    preview["strategy"] = strat
    return {"ok": True, "primary_tp_exit_leg": tp_leg, "hedge_sl_exit_leg": sl_leg}


def persist_confirmed_hedge_trigger_to_session_preview(
    *,
    session_doc: dict[str, Any],
    preview: dict[str, Any],
    live_line_ref: str,
    trigger_price_exchange: str,
    preview_root: Any | None = None,
) -> dict[str, Any]:
    """After confirmed native hedge trigger amend — session order_map + preview line stay aligned."""
    ref = str(live_line_ref or "")
    px = format(Decimal(str(trigger_price_exchange)), "f")
    omap = dict(session_doc.get("order_map") or {})
    mapped = dict(omap.get(ref) or {})
    if not mapped:
        return {"ok": False, "reason": "no_order_map_row"}
    mapped["confirmed_trigger_price"] = px
    omap[ref] = mapped
    session_doc["order_map"] = omap
    lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
    if str(mapped.get("order_id") or "") == str(lc.get("hedge_order_id") or "") or not lc.get("hedge_trigger_price"):
        lc["hedge_trigger_price"] = px
        session_doc["hedge_lifecycle_p1hfg"] = lc
    line = _preview_line_for_ref(preview, ref)
    chart_sync: dict[str, Any] = {"ok": False, "skipped": "no_preview_line"}
    if line is not None:
        line["trigger_price_exchange"] = px
        line["trigger_price_raw"] = px
        line["exchange_trigger_price"] = px
        preview["revision"] = int(preview.get("revision") or 0) + 1
        chart_sync = {"ok": True, "live_line_ref": ref, "trigger_price_exchange": px}
        from .hlm_live_store_v1 import resolve_live_preview_dir, save_preview

        if not preview.get("symbol") and session_doc.get("symbol"):
            preview["symbol"] = session_doc["symbol"]
        if not preview.get("live_setup_id") and session_doc.get("live_setup_id"):
            preview["live_setup_id"] = session_doc["live_setup_id"]
        save_preview(preview, root=preview_root if preview_root is not None else resolve_live_preview_dir())
    return {"ok": True, "live_line_ref": ref, "confirmed_trigger_price": px, "chart_sync": chart_sync}


def persist_confirmed_ws_entry_fill(
    *,
    symbol: str,
    live_setup_id: str,
    fill_price: Decimal,
    order_id: str | None = None,
    order_link_id: str | None = None,
    preview: dict[str, Any] | None = None,
    preview_root: Any = None,
    exec_root: Any = None,
    workspace: Any | None = None,
) -> dict[str, Any]:
    """Persist confirmed market/limit entry fill price for chart overlays and preview (informational)."""
    from .hlm_instrument_precision_v1 import round_trade_price
    from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
    from .hlm_live_real_store_v1 import load_real_session, save_real_session
    from .hlm_live_store_v1 import load_preview, resolve_live_preview_dir, save_preview

    sym = symbol.upper()
    px = round_trade_price(sym, fill_price)
    px_s = format(px, "f")
    prev_root = preview_root if preview_root is not None else resolve_live_preview_dir()
    sess_root = exec_root if exec_root is not None else prev_root
    doc = load_real_session(sym, live_setup_id, root=sess_root) or {
        "symbol": sym,
        "live_setup_id": live_setup_id,
    }
    from .hlm_live_entry_fill_authority_v1 import clear_obsolete_real_entry_fill_fields

    clear_obsolete_real_entry_fill_fields(doc)
    doc["entry_fill_price_exchange"] = px_s
    doc["confirmed_entry_fill_price"] = px_s
    disabled = [str(x) for x in (doc.get("disabled_line_refs") or []) if str(x) != LIVE_ENTRY_REF]
    doc["disabled_line_refs"] = disabled
    omap = dict(doc.get("order_map") or {})
    entry_row = dict(omap.get(LIVE_ENTRY_REF) or {})
    entry_row["confirmed_limit_price"] = px_s
    if doc.get("trade_generation") is not None:
        entry_row["trade_generation"] = int(doc.get("trade_generation"))
    if order_id:
        entry_row["order_id"] = str(order_id)
    if order_link_id:
        entry_row["order_link_id"] = str(order_link_id)
    omap[LIVE_ENTRY_REF] = entry_row
    doc["order_map"] = omap
    save_real_session(doc, root=sess_root)

    prev = preview if preview is not None else load_preview(sym, live_setup_id, root=prev_root)
    chart_sync: dict[str, Any] = {"ok": False, "skipped": "no_preview"}
    if prev is not None:
        strat = dict(prev.get("strategy") or {})
        strat["confirmed_entry_fill_price"] = px_s
        prev["strategy"] = strat
        pe = dict(prev.get("pending_entry") or {})
        pe["assumed_fill_price"] = px_s
        prev["pending_entry"] = pe
        for line in prev.get("action_lines") or []:
            if str(line.get("hedge_action") or "") != "main_long_open":
                continue
            line["trigger_price_exchange"] = px_s
            line["trigger_price_raw"] = px_s
            sim_id = str(line.get("sim_drawing_id") or "")
            if workspace is not None and sim_id:
                chart_sync = sync_chart_hedge_hline_price(
                    workspace,
                    drawing_id=sim_id,
                    symbol=sym,
                    price_exchange=px,
                )
            break
        prev["revision"] = int(prev.get("revision") or 0) + 1
        save_preview(prev, root=prev_root)
    return {
        "ok": True,
        "entry_fill_price_exchange": px_s,
        "chart_sync": chart_sync,
    }