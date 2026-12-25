"""Trading Box V2 — server-authoritative cards from preview + REAL session (reuse only)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping

from hlm.chart.constants import (
    HEDGE_ACTION_HEDGE_CLOSE_25,
    HEDGE_ACTION_HEDGE_CLOSE_REST,
    HEDGE_ACTION_HEDGE_OPEN_50,
    HEDGE_ACTION_RE_HEDGE_50,
)
from hlm.chart.preview_projection import chart_lines_from_preview
from hlm.reconciliation.flat_position_lifecycle import FLAT_RECONCILE_STATUS

from .hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_CANCELLED,
    CLOSE_REST_FILLED,
    HEDGE_FILLED,
    HEDGE_PARTIALLY_FILLED,
    HEDGE_PENDING_TRIGGER,
    HEDGE_REJECTED,
    REHEDGE_ACTIVE,
    TP_ACTIVE,
    TP_FILLED,
    TP_REJECTED,
    merge_lifecycle,
)
from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF

_STRATEGY_PREVIEW_ACTIONS = frozenset(
    {HEDGE_ACTION_HEDGE_OPEN_50, HEDGE_ACTION_HEDGE_CLOSE_25, HEDGE_ACTION_RE_HEDGE_50}
)

_HEDGE_BOX_ACTIONS = _STRATEGY_PREVIEW_ACTIONS | {HEDGE_ACTION_HEDGE_CLOSE_REST}

_CLOSE_REST_TERMINAL = frozenset({CLOSE_REST_FILLED, CLOSE_REST_CANCELLED, "CLOSE_REST_REJECTED"})


def _signed_close_rest_offset_for_preview(preview: Mapping[str, Any]) -> str | None:
    from hlm.strategy.close_rest import (
        CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2,
        canonical_close_rest_offset_display,
        parse_close_rest_offset_percent,
    )

    strat = preview.get("strategy") or {}
    raw = strat.get("close_rest_offset_pct")
    if raw is None or str(raw).strip() == "":
        return None
    sem = str(strat.get("close_rest_offset_pct_semantics") or "")
    parsed = parse_close_rest_offset_percent(
        str(raw),
        apply_legacy_migration=(sem != CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2),
    )
    if not parsed.get("ok"):
        return None
    return canonical_close_rest_offset_display(parsed["signed_percent"])


def _planned_qty_fraction(preview: Mapping[str, Any] | None) -> dict[str, str | None]:
    out = {"open": None, "tp": None, "rehedge": None, "close_rest": None}
    if preview is None:
        return out
    strat = preview.get("strategy") or {}
    try:
        q0 = Decimal(str(strat.get("planned_long_qty") or "0"))
    except Exception:
        return out
    if q0 <= 0:
        return out
    out["open"] = str(int(q0 * Decimal("0.5")))
    out["tp"] = str(int(q0 * Decimal("0.25")))
    out["rehedge"] = str(int(q0 * Decimal("0.25")))
    out["close_rest"] = out["rehedge"]
    return out


def _phase(session_doc: Mapping[str, Any] | None, preview: Mapping[str, Any] | None) -> str:
    from .hlm_live_pending_entry_v1 import pending_entry_session_active

    doc = dict(session_doc or {})
    if pending_entry_session_active(doc):
        return "pending_entry"
    if (
        str(doc.get("entry_submit_status") or "") == FLAT_RECONCILE_STATUS
        and not doc.get("real_session_active")
    ):
        return "flat_retired"
    if doc.get("real_session_active"):
        return "real_active"
    if preview and preview.get("real_session_active"):
        return "real_active"
    return "planned"


def _normalize_status(
    raw: str | None,
    *,
    phase_hint: str | None = None,
) -> tuple[str, str]:
    """Return (display_label_de, status_phase)."""
    if phase_hint in ("planned", "pending_entry", "flat_retired"):
        return "vorbereitet", "planned"
    u = str(raw or "DRAFT").strip().upper()
    if u in ("", "DRAFT", "VORBEREITET"):
        return "vorbereitet", "planned"
    if u in ("ACTIVE",):
        return "aktiv", "active"
    if u in ("REPLACING",):
        return "wird aktualisiert", "active"
    if u in ("FILLED", "SIM_FILLED"):
        return "ausgeführt", "filled"
    if u in ("CANCELLED", "CANCELED", "CANCEL"):
        return "storniert", "cancelled"
    if u in ("REJECTED",):
        return "abgelehnt", "cancelled"
    if u in ("UNKNOWN",):
        return "unbekannt", "unknown"
    return str(raw), "unknown"


def _order_map_row_trade_generation_current(session: Mapping[str, Any], row: Mapping[str, Any]) -> bool:
    """Reject rows stamped with a prior trade_generation (native exit / accounting stamps)."""
    row_tg = row.get("trade_generation")
    if row_tg is None:
        return True
    try:
        return int(row_tg) == int(session.get("trade_generation") or 1)
    except (TypeError, ValueError):
        return False


def _expected_order_link_generation_for_pick(
    session: Mapping[str, Any],
    *,
    hedge_action: str,
    live_line_ref: str,
) -> int:
    """Current link generation for UI binding — not inferred from stale order_map.generation on the candidate."""
    from .hlm_logical_order_link_v1 import _identity_row

    trade_gen = int(session.get("trade_generation") or 1)
    ident = _identity_row(dict(session), live_line_ref)
    if ident.get("trade_generation") is not None:
        try:
            if int(ident["trade_generation"]) != trade_gen:
                return -1
        except (TypeError, ValueError):
            return -1
    if ident.get("order_link_generation") is not None:
        try:
            return int(ident["order_link_generation"])
        except (TypeError, ValueError):
            pass
    action = str(hedge_action or "").strip()
    if action == "hedge_open_50":
        return trade_gen
    if action == "re_hedge_50":
        lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
        try:
            cycle = int(lc.get("rehedge_cycle_gen") or 0)
        except (TypeError, ValueError):
            cycle = 0
        entry_gen = int(session.get("entry_order_link_generation") or trade_gen)
        return max(1, entry_gen + cycle)
    entry_gen = int(session.get("entry_order_link_generation") or trade_gen)
    return max(1, entry_gen)


def _archived_filled_partial_tp_row(
    session: Mapping[str, Any],
) -> tuple[str, dict[str, Any]] | None:
    """Intentional post-fill archive row — requires exchange FILLED on row, not prior_order_id alone."""
    from hlm.core.state_machine.snapshot_derive import partial_tp_fill_confirmed, partial_tp_order_bound

    lifecycle = merge_lifecycle(dict(session))
    if not partial_tp_fill_confirmed(session_doc=dict(session), lifecycle=lifecycle):
        return None
    if partial_tp_order_bound(dict(session)):
        return None
    omap = session.get("order_map") or {}
    if not isinstance(omap, dict):
        return None
    for ref, row in omap.items():
        if ref == LIVE_ENTRY_REF or not isinstance(row, dict):
            continue
        if str(row.get("hedge_action") or "") != HEDGE_ACTION_HEDGE_CLOSE_25:
            continue
        if str(row.get("order_id") or "").strip():
            continue
        ex = str(row.get("exchange_status") or row.get("execution_status") or "").upper()
        if ex not in ("FILLED", "SIM_FILLED"):
            continue
        if not _order_map_row_trade_generation_current(session, row):
            continue
        return str(ref), dict(row)
    return None


def _pick_order_map_row(session: Mapping[str, Any], hedge_action: str) -> tuple[str, dict[str, Any]] | None:
    omap = session.get("order_map") or {}
    if not isinstance(omap, dict):
        return None
    candidates: list[tuple[str, dict[str, Any]]] = []
    for ref, row in omap.items():
        if ref == LIVE_ENTRY_REF or not isinstance(row, dict):
            continue
        if str(row.get("hedge_action") or "") != hedge_action:
            continue
        oid = str(row.get("order_id") or "").strip()
        if not oid:
            continue
        if not _order_map_row_trade_generation_current(session, row):
            continue
        ref_s = str(ref)
        expected = _expected_order_link_generation_for_pick(
            session, hedge_action=hedge_action, live_line_ref=ref_s
        )
        if expected < 1:
            continue
        gen_raw = row.get("generation")
        try:
            link_gen = int(gen_raw) if gen_raw is not None else expected
        except (TypeError, ValueError):
            link_gen = expected
        if link_gen != expected:
            continue
        candidates.append((ref_s, row))
    if not candidates:
        return None
    candidates.sort(key=lambda c: c[0])
    ref, row = candidates[0]
    return ref, row


def _preview_line_for_action(preview: Mapping[str, Any] | None, hedge_action: str) -> dict[str, Any] | None:
    if not preview:
        return None
    found: dict[str, Any] | None = None
    for raw in preview.get("action_lines") or []:
        if not isinstance(raw, dict):
            continue
        if str(raw.get("hedge_action") or "") == hedge_action:
            found = raw
    return found


def _planned_card(
    *,
    hedge_action: str,
    preview: Mapping[str, Any] | None,
    qty_fallback: dict[str, str | None],
    live_line_ref: str | None = None,
) -> dict[str, Any]:
    line = _preview_line_for_action(preview, hedge_action)
    ref = live_line_ref or (str(line.get("live_line_ref") or "") if line else "")
    px = None
    if line:
        px = line.get("trigger_price_exchange") or line.get("trigger_price_raw")
    label, st_phase = _normalize_status("DRAFT", phase_hint="planned")
    card: dict[str, Any] = {
        "visible": True,
        "hedge_action": hedge_action,
        "trigger_price": px,
        "status": label,
        "status_phase": st_phase,
        "live_line_ref": ref or None,
    }
    if hedge_action == HEDGE_ACTION_HEDGE_OPEN_50:
        card["remaining_qty"] = qty_fallback.get("open")
    elif hedge_action == HEDGE_ACTION_HEDGE_CLOSE_25:
        card["remaining_qty"] = qty_fallback.get("tp")
    elif hedge_action == HEDGE_ACTION_RE_HEDGE_50:
        card["remaining_qty"] = qty_fallback.get("rehedge")
    elif hedge_action == HEDGE_ACTION_HEDGE_CLOSE_REST:
        card["remaining_qty"] = qty_fallback.get("close_rest")
    return card


def _lifecycle_qty_positive(val: Any) -> bool:
    if val is None:
        return False
    s = str(val).strip()
    if not s:
        return False
    try:
        return Decimal(s) > 0
    except Exception:
        return True


def _hedge_open_active_lifecycle_qty(lifecycle: Mapping[str, Any]) -> Any:
    """Order qty for trading box — cum fill when >0, else authoritative submitted qty (not zero cum)."""
    cum = lifecycle.get("hedge_cum_filled_qty")
    if _lifecycle_qty_positive(cum):
        return cum
    sub = lifecycle.get("hedge_submitted_qty")
    if sub is not None and str(sub).strip():
        return sub
    return cum


def _lifecycle_status_override(hedge_action: str, lifecycle: dict[str, Any]) -> tuple[str | None, str | None]:
    """Optional (execution_status, qty) from lifecycle when order_map row exists."""
    if hedge_action == HEDGE_ACTION_HEDGE_OPEN_50:
        st = str(lifecycle.get("hedge_state") or "")
        if st == HEDGE_FILLED:
            return "FILLED", lifecycle.get("hedge_cum_filled_qty")
        if st in (HEDGE_PENDING_TRIGGER, HEDGE_PARTIALLY_FILLED):
            return "ACTIVE", _hedge_open_active_lifecycle_qty(lifecycle)
        if st == HEDGE_REJECTED:
            return "REJECTED", None
    if hedge_action == HEDGE_ACTION_HEDGE_CLOSE_25:
        st = str(lifecycle.get("tp_state") or "")
        if st == TP_FILLED:
            return "FILLED", lifecycle.get("tp_filled_qty") or lifecycle.get("tp_submitted_qty")
        if st == TP_ACTIVE:
            return "ACTIVE", lifecycle.get("tp_submitted_qty") or lifecycle.get("tp_filled_qty")
        if st == TP_REJECTED:
            return "REJECTED", None
    if hedge_action == HEDGE_ACTION_RE_HEDGE_50:
        st = str(lifecycle.get("rehedge_state") or "")
        if st == REHEDGE_ACTIVE:
            return "ACTIVE", lifecycle.get("rehedge_submitted_qty") or lifecycle.get("rehedge_filled_qty")
    return None, None


def _merge_real_card(
    *,
    hedge_action: str,
    base: dict[str, Any],
    session: Mapping[str, Any],
    lifecycle: dict[str, Any],
) -> dict[str, Any]:
    card = dict(base)
    picked = _pick_order_map_row(session, hedge_action)
    if not picked and hedge_action == HEDGE_ACTION_HEDGE_CLOSE_25:
        picked = _archived_filled_partial_tp_row(session)
    if not picked:
        lc_st, lc_qty = _lifecycle_status_override(hedge_action, lifecycle)
        if lc_st:
            label, st_phase = _normalize_status(lc_st)
            card["status"] = label
            card["status_phase"] = st_phase
            if lc_qty is not None and _lifecycle_qty_positive(lc_qty):
                card["remaining_qty"] = str(lc_qty).strip()
            return card
        label, st_phase = _normalize_status(card.get("status"), phase_hint="planned")
        card["status"] = label
        card["status_phase"] = st_phase
        return card
    ref, row = picked
    card["live_line_ref"] = ref
    trig = row.get("confirmed_trigger_price") or row.get("trigger_price_exchange") or row.get("exchange_trigger_price")
    if trig is not None and str(trig).strip():
        card["trigger_price"] = str(trig).strip()
    exec_st = str(row.get("execution_status") or "ACTIVE").upper()
    lc_st, lc_qty = _lifecycle_status_override(hedge_action, lifecycle)
    if lc_st:
        exec_st = lc_st
    if exec_st == "DRAFT" and str(row.get("order_id") or "").strip():
        exec_st = "ACTIVE"
    label, st_phase = _normalize_status(exec_st)
    if st_phase == "active" and lc_st == "FILLED":
        label, st_phase = _normalize_status("FILLED")
    card["status"] = label
    card["status_phase"] = st_phase
    if lc_qty is not None and _lifecycle_qty_positive(lc_qty):
        card["remaining_qty"] = str(lc_qty).strip()
    elif row.get("qty") is not None and str(row.get("qty")).strip():
        card["remaining_qty"] = str(row.get("qty")).strip()
    card["exchange_order_id"] = str(row.get("order_id") or "") or None
    return card


def _close_rest_card_from_visibility(
    visibility: Mapping[str, Any],
    *,
    qty_fallback: dict[str, str | None],
    preview_line: dict[str, Any] | None,
) -> dict[str, Any] | None:
    phase = str(visibility.get("phase") or "idle")
    if phase == "idle" and not visibility.get("exchange_order_id") and not preview_line:
        return None
    trig = visibility.get("confirmed_trigger_price") or visibility.get("desired_trigger_price")
    if trig is None and preview_line:
        trig = preview_line.get("trigger_price_exchange") or preview_line.get("trigger_price_raw")
    qty = visibility.get("remaining_short_qty") or qty_fallback.get("close_rest")
    state = str(visibility.get("lifecycle_state") or "")
    if phase == "terminal" or state in _CLOSE_REST_TERMINAL:
        if state == CLOSE_REST_FILLED:
            label, st_phase = _normalize_status("FILLED")
        elif state == CLOSE_REST_CANCELLED:
            label, st_phase = _normalize_status("CANCELLED")
        else:
            label, st_phase = _normalize_status("FILLED")
    elif phase == "active" and visibility.get("exchange_confirmed_active"):
        label, st_phase = _normalize_status("ACTIVE")
    elif phase in ("submitting", "unknown"):
        label, st_phase = _normalize_status("REPLACING" if phase == "submitting" else "UNKNOWN")
    elif phase == "deferred":
        label, st_phase = _normalize_status("DRAFT", phase_hint="planned")
    else:
        label, st_phase = _normalize_status("DRAFT", phase_hint="planned")
    card = {
        "visible": True,
        "hedge_action": HEDGE_ACTION_HEDGE_CLOSE_REST,
        "trigger_price": trig,
        "remaining_qty": qty,
        "status": label,
        "status_phase": st_phase,
        "defer_reason": visibility.get("defer_reason"),
        "live_line_ref": preview_line.get("live_line_ref") if preview_line else None,
    }
    if visibility.get("exchange_order_id"):
        card["exchange_order_id"] = visibility.get("exchange_order_id")
    return card


def close_rest_trading_box_panel(visibility: Mapping[str, Any]) -> dict[str, Any]:
    """`hedge_panel_status.close_rest_trading_box` — same visibility as Trading Box card."""
    phase = str(visibility.get("phase") or "idle")
    trig = visibility.get("confirmed_trigger_price") or visibility.get("desired_trigger_price")
    visible = phase not in ("idle",) or bool(visibility.get("exchange_order_id"))
    card = _close_rest_card_from_visibility(visibility, qty_fallback={}, preview_line=None) or {}
    labels = {
        "deferred": "Close Rest zurückgestellt",
        "active": "Close Rest aktiv",
        "submitting": "Close Rest wird gesendet",
        "terminal": "Close Rest abgeschlossen",
        "waiting_partial_tp": "Close Rest wartet auf Partial TP",
        "unknown": "Close Rest unbekannt",
    }
    return {
        "visible": visible and card.get("visible", True),
        "trigger_price": trig,
        "remaining_qty": visibility.get("remaining_short_qty"),
        "status_label_de": card.get("status") or labels.get(phase, "—"),
        "defer_reason": visibility.get("defer_reason"),
    }


def build_trading_box_v2_authoritative(
    preview: Mapping[str, Any] | None,
    *,
    session_doc: Mapping[str, Any] | None = None,
    close_rest_visibility: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    phase = _phase(session_doc, preview)
    qty_fallback = _planned_qty_fraction(preview)
    session = dict(session_doc or {})
    lifecycle = merge_lifecycle(session) if session else {}
    trade_gen = int(session.get("trade_generation") or 1) if session else None

    by_action: dict[str, Any] = {}
    preview_actions = {
        str(ln.get("hedge_action") or "")
        for ln in ((preview or {}).get("action_lines") or []) if isinstance(ln, dict)
    }

    def include_action(action: str) -> bool:
        if phase == "flat_retired":
            return action in _STRATEGY_PREVIEW_ACTIONS and action in preview_actions
        if action == HEDGE_ACTION_HEDGE_CLOSE_REST and phase == "flat_retired":
            return False
        return action in _HEDGE_BOX_ACTIONS

    for rec in chart_lines_from_preview(preview):
        ha = rec.identity.hedge_action
        if not include_action(ha):
            continue
        if ha == HEDGE_ACTION_HEDGE_CLOSE_REST and phase == "flat_retired":
            continue
        base = _planned_card(
            hedge_action=ha,
            preview=preview,
            qty_fallback=qty_fallback,
            live_line_ref=rec.identity.live_line_ref,
        )
        if phase == "real_active":
            base = _merge_real_card(
                hedge_action=ha,
                base=base,
                session=session,
                lifecycle=lifecycle,
            )
        elif phase in ("planned", "pending_entry", "flat_retired"):
            ex = str(rec.exchange_status or "").upper()
            if ex in ("ACTIVE", "REPLACING") and phase != "real_active":
                base["status"], base["status_phase"] = _normalize_status("DRAFT", phase_hint="planned")
            else:
                base["status"], base["status_phase"] = _normalize_status(rec.exchange_status, phase_hint="planned")
        by_action[ha] = base

    for action in _STRATEGY_PREVIEW_ACTIONS:
        if phase == "flat_retired" and action not in preview_actions:
            continue
        if action in by_action:
            continue
        if not include_action(action):
            continue
        card = _planned_card(hedge_action=action, preview=preview, qty_fallback=qty_fallback)
        if phase == "real_active":
            card = _merge_real_card(hedge_action=action, base=card, session=session, lifecycle=lifecycle)
        by_action[action] = card

    if phase != "flat_retired" and HEDGE_ACTION_HEDGE_CLOSE_REST not in by_action:
        cr_line = _preview_line_for_action(preview, HEDGE_ACTION_HEDGE_CLOSE_REST)
        if phase == "real_active" and close_rest_visibility:
            cr_card = _close_rest_card_from_visibility(
                close_rest_visibility,
                qty_fallback=qty_fallback,
                preview_line=cr_line,
            )
            if cr_card:
                by_action[HEDGE_ACTION_HEDGE_CLOSE_REST] = cr_card
        elif cr_line and phase in ("planned", "pending_entry"):
            by_action[HEDGE_ACTION_HEDGE_CLOSE_REST] = _planned_card(
                hedge_action=HEDGE_ACTION_HEDGE_CLOSE_REST,
                preview=preview,
                qty_fallback=qty_fallback,
            )
        elif phase == "planned" and preview and HEDGE_ACTION_HEDGE_OPEN_50 in by_action:
            off = _signed_close_rest_offset_for_preview(preview)
            open_card = by_action.get(HEDGE_ACTION_HEDGE_OPEN_50) or {}
            if off and open_card.get("trigger_price"):
                from hlm.chart.close_rest_binding import close_rest_trigger_from_executed_hedge
                from hlm.chart.exchange_projection import ChartPricePrecision

                open_px = open_card["trigger_price"]
                prec = ChartPricePrecision(tick_size=Decimal("0.00001"), price_decimal_places=5)
                calc = close_rest_trigger_from_executed_hedge(
                    hedge_executed_price=str(open_px),
                    signed_offset_pct=off,
                    precision=prec,
                    strategy=dict(preview.get("strategy") or {}),
                )
                if calc.get("ok"):
                    by_action[HEDGE_ACTION_HEDGE_CLOSE_REST] = {
                        "visible": True,
                        "hedge_action": HEDGE_ACTION_HEDGE_CLOSE_REST,
                        "trigger_price": calc["trigger_price_exchange"],
                        "remaining_qty": qty_fallback.get("close_rest"),
                        "status": "vorbereitet",
                        "status_phase": "planned",
                    }

    return {
        "cards": by_action,
        "preview_revision": preview.get("revision") if preview else None,
        "read_model": "chart_lines_from_preview+session",
        "phase": phase,
        "trade_generation": trade_gen,
    }