"""Dashboard API ↔ Central Chart Line Manager bridge (isolated / fake-exchange integration)."""

from __future__ import annotations

import os
from decimal import Decimal
from typing import Any, Mapping

from hlm.chart.commands import ChartLineWriteCommand, ChartLineWriteKind
from hlm.chart.constants import (
    HEDGE_ACTION_HEDGE_CLOSE_25,
    HEDGE_ACTION_HEDGE_CLOSE_REST,
    HEDGE_ACTION_HEDGE_OPEN_50,
    HEDGE_ACTION_RE_HEDGE_50,
)
from hlm.chart.exchange_projection import ChartPricePrecision
from hlm.chart.lifecycle_events import ConfirmedFillEvent, ConfirmedFillKind
from hlm.chart.lifecycle_sync import AutomaticChartLifecycleSynchronizer
from hlm.chart.models import ChartSessionScope
from hlm.chart.preview_projection import chart_lines_from_preview
from hlm.chart.reset import CentralChartLineManagerReset, ChartResetGateSnapshot, ChartResetRequest
from hlm.chart.writer import CentralChartLineManagerWriter
from hlm.core.direction.profile import profile_for_side
from hlm.core.models.trading_state_view import CentralTradingStateView
from hlm.core.state_machine.constants import S8_HEDGE_CYCLE_ACTIVE
from hlm.strategy.close_rest import (
    CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2,
    canonical_close_rest_offset_display,
    parse_close_rest_offset_percent,
)

_WRITER = CentralChartLineManagerWriter()
_RESET = CentralChartLineManagerReset()
_LIFECYCLE = AutomaticChartLifecycleSynchronizer()


def dashboard_chart_api_integration_enabled() -> bool:
    return os.environ.get("HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }


def legacy_preview_line_writes_suppressed() -> bool:
    """When True, operator line price mutations must go through ``CentralChartLineManagerWriter`` only."""
    return dashboard_chart_api_integration_enabled()


def scope_from_preview(preview: Mapping[str, Any]) -> ChartSessionScope:
    tg = preview.get("trade_generation")
    try:
        gen = int(tg) if tg is not None else 1
    except (TypeError, ValueError):
        gen = 1
    ps = str(preview.get("primary_side") or "long").strip().lower()
    return ChartSessionScope(
        symbol=str(preview.get("symbol") or "").upper(),
        live_setup_id=str(preview.get("live_setup_id") or ""),
        trade_generation=gen,
        primary_side=ps,
    )


def stamp_close_rest_signed_v2_on_strategy(strat: dict[str, Any]) -> bool:
    raw = strat.get("close_rest_offset_pct")
    if raw is None or str(raw).strip() == "":
        strat.pop("close_rest_offset_pct_semantics", None)
        return False
    parsed = parse_close_rest_offset_percent(str(raw), apply_legacy_migration=False)
    if not parsed.get("ok"):
        return False
    strat["close_rest_offset_pct"] = canonical_close_rest_offset_display(parsed["signed_percent"])
    strat["close_rest_offset_pct_semantics"] = CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2
    lc = dict(strat.get("hedge_lifecycle_p1hfg") or {})
    lc["close_rest_offset_pct"] = strat["close_rest_offset_pct"]
    lc["close_rest_offset_pct_semantics"] = CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2
    strat["hedge_lifecycle_p1hfg"] = lc
    return True


def signed_close_rest_offset_for_preview(preview: Mapping[str, Any]) -> str | None:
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


def apply_operator_drag_via_writer(
    *,
    preview: dict[str, Any],
    line: dict[str, Any],
    body: Mapping[str, Any],
    precision: ChartPricePrecision,
) -> dict[str, Any]:
    expected = body.get("revision")
    try:
        exp_rev = int(expected) if expected is not None else int(preview.get("revision") or 0)
    except (TypeError, ValueError):
        exp_rev = int(preview.get("revision") or 0)
    scope = scope_from_preview(preview)
    ref = str(line.get("live_line_ref") or "")
    raw_px = body.get("trigger_price") or body.get("price")
    cmd = ChartLineWriteCommand(
        kind=ChartLineWriteKind.UPDATE_OPERATOR_PRICE,
        scope=scope,
        expected_preview_revision=exp_rev,
        live_line_ref=ref,
        operator_trigger_raw=str(raw_px),
        precision=precision,
    )
    out = _WRITER.apply(cmd, preview=preview, session_doc={})
    return {
        "ok": out.ok,
        "blockers": list(out.blockers),
        "preview_revision": out.preview_revision,
        "writer_path": "central_chart_line_manager",
    }


def build_trading_box_v2(
    preview: Mapping[str, Any] | None,
    *,
    session_doc: Mapping[str, Any] | None = None,
    close_rest_visibility: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    try:
        from research_charts.hlm_trading_box_v2_authority_v1 import build_trading_box_v2_authoritative

        return build_trading_box_v2_authoritative(
            preview,
            session_doc=session_doc,
            close_rest_visibility=close_rest_visibility,
        )
    except ImportError:
        return _build_trading_box_v2_preview_fallback(preview)


def _build_trading_box_v2_preview_fallback(preview: Mapping[str, Any] | None) -> dict[str, Any]:
    """Preview-only fallback when dashboard package is not on PYTHONPATH."""
    lines = chart_lines_from_preview(preview)
    by_action: dict[str, Any] = {}
    qty_fallback = _planned_qty_fraction(preview)
    for rec in lines:
        ha = rec.identity.hedge_action
        ex_px = rec.prices.trigger_price_exchange or rec.prices.trigger_price_raw
        card = {
            "visible": True,
            "hedge_action": ha,
            "trigger_price": ex_px,
            "status": rec.exchange_status or "vorbereitet",
            "live_line_ref": rec.identity.live_line_ref,
        }
        if ha == HEDGE_ACTION_HEDGE_OPEN_50:
            card["remaining_qty"] = qty_fallback.get("open")
        elif ha == HEDGE_ACTION_HEDGE_CLOSE_25:
            card["remaining_qty"] = qty_fallback.get("tp")
        elif ha == HEDGE_ACTION_RE_HEDGE_50:
            card["remaining_qty"] = qty_fallback.get("rehedge")
        elif ha == HEDGE_ACTION_HEDGE_CLOSE_REST:
            card["remaining_qty"] = qty_fallback.get("close_rest")
        by_action[ha] = card
    return {
        "cards": by_action,
        "preview_revision": preview.get("revision") if preview else None,
        "read_model": "chart_lines_from_preview",
    }


def _close_rest_card_from_signed_v2_preview(
    preview: Mapping[str, Any],
    by_action: dict[str, Any],
    qty_fallback: dict[str, str | None],
) -> dict[str, Any] | None:
    from hlm.chart.close_rest_binding import close_rest_trigger_from_executed_hedge

    open_card = by_action.get(HEDGE_ACTION_HEDGE_OPEN_50)
    hedge_px = open_card.get("trigger_price") if open_card else None
    if hedge_px is None or str(hedge_px).strip() == "":
        return None
    off = signed_close_rest_offset_for_preview(preview)
    if not off:
        return None
    prec = ChartPricePrecision(tick_size=Decimal("0.00001"), price_decimal_places=5)
    calc = close_rest_trigger_from_executed_hedge(
        hedge_executed_price=str(hedge_px),
        signed_offset_pct=off,
        precision=prec,
        strategy=dict(preview.get("strategy") or {}),
    )
    if not calc.get("ok"):
        return None
    return {
        "visible": True,
        "hedge_action": HEDGE_ACTION_HEDGE_CLOSE_REST,
        "trigger_price": calc["trigger_price_exchange"],
        "remaining_qty": qty_fallback.get("close_rest"),
        "status": "vorbereitet",
    }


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


def _close_rest_panel_from_session(session_doc: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if session_doc is None:
        return None
    lc = session_doc.get("hedge_lifecycle_p1hfg") or {}
    if not lc.get("close_rest_state") and not lc.get("close_rest_done"):
        return None
    return {
        "visible": True,
        "hedge_action": HEDGE_ACTION_HEDGE_CLOSE_REST,
        "trigger_price": lc.get("close_rest_trigger_price") or lc.get("confirmed_close_rest_trigger"),
        "remaining_qty": lc.get("close_rest_remaining_qty") or lc.get("close_rest_qty"),
        "status": str(lc.get("close_rest_state") or "active"),
    }


def assess_v2_reset(
    *,
    preview: Mapping[str, Any] | None,
    session_doc: Mapping[str, Any] | None,
    body: Mapping[str, Any],
    gate_ok: bool,
    gate_blockers: tuple[str, ...] = (),
) -> dict[str, Any]:
    live_id = ""
    if preview:
        live_id = str(preview.get("live_setup_id") or "")
    if not live_id:
        live_id = str(body.get("live_setup_id") or "")
    scope = ChartSessionScope(
        symbol=str(body.get("symbol") or "").upper(),
        live_setup_id=live_id,
        trade_generation=int((session_doc or {}).get("trade_generation") or 1),
        primary_side=str((preview or {}).get("primary_side") or body.get("primary_side") or "long"),
    )
    req = ChartResetRequest(
        scope=scope,
        mode="live_safe_setup",
        confirm=True,
        gate=ChartResetGateSnapshot(ok=gate_ok, blockers=gate_blockers),
        body=body,
    )
    outcome = _RESET.assess(req, preview=preview, session_doc=session_doc)
    seed = None
    if outcome.ok and outcome.new_preview_id:
        seed = _RESET.build_fresh_preview_seed(
            scope=scope,
            preserved_preferences=outcome.preserved_preferences,
            new_preview_id=outcome.new_preview_id,
            primary_side=scope.primary_side,
        )
    return {
        "ok": outcome.ok,
        "blockers": list(outcome.blockers),
        "client_revision_watermark": outcome.client_revision_watermark,
        "preserved_preferences": dict(outcome.preserved_preferences),
        "fresh_preview_seed": seed,
    }


def reject_stale_preview_payload(
    *,
    scope: ChartSessionScope,
    watermark: int,
    incoming: Mapping[str, Any],
) -> str | None:
    return _RESET.reject_stale_preview_rehydrate(
        scope=scope,
        current_watermark=watermark,
        incoming_preview=incoming,
    )


def map_worker_row_to_fill_event(row: Mapping[str, Any], *, scope: ChartSessionScope) -> ConfirmedFillEvent | None:
    if str(row.get("applied") or "") != "applied":
        return None
    action = str(row.get("hedge_action") or row.get("action") or "").strip()
    kind: ConfirmedFillKind | None = None
    if action in ("hedge_open_50", "HEDGE_OPEN_50"):
        kind = ConfirmedFillKind.HEDGE_OPEN_FILL
    elif action in ("hedge_close_25", "partial_tp", "HEDGE_CLOSE_25"):
        kind = ConfirmedFillKind.PARTIAL_TP_FILL
    elif action in ("hedge_close_rest", "CLOSE_REST"):
        kind = ConfirmedFillKind.CLOSE_REST_FILL
    elif action in ("re_hedge_50", "REHEDGE"):
        kind = ConfirmedFillKind.RE_HEDGE_FILL
    if kind is None:
        return None
    strat_offset = row.get("close_rest_offset_pct") or row.get("signed_close_rest_offset_pct")
    return ConfirmedFillEvent(
        kind=kind,
        correlation_id=str(row.get("correlation_id") or row.get("exec_id") or ""),
        trade_generation=scope.trade_generation,
        live_setup_id=scope.live_setup_id,
        fill_seq=int(row.get("fill_seq") or 0),
        executed_price=str(row.get("fill_price") or row.get("avg_price") or row.get("executed_price") or ""),
        executed_qty=str(row.get("fill_qty") or row.get("qty") or row.get("executed_qty") or ""),
        order_id=str(row.get("order_id") or "") or None,
        live_line_ref=str(row.get("live_line_ref") or "") or None,
        order_link_id=str(row.get("order_link_id") or "") or None,
        signed_close_rest_offset_pct=str(strat_offset) if strat_offset not in (None, "") else None,
    )


def apply_chart_lifecycle_from_worker_results(
    *,
    preview: dict[str, Any],
    session_doc: dict[str, Any],
    worker_results: list[dict[str, Any]],
    precision: ChartPricePrecision,
) -> dict[str, Any]:
    scope = scope_from_preview(preview)
    profile = profile_for_side(scope.primary_side)
    applied: list[dict[str, Any]] = []
    offset = signed_close_rest_offset_for_preview(preview)
    state_view = CentralTradingStateView(
        symbol=scope.normalized_symbol(),
        live_setup_id=scope.live_setup_id,
        trade_generation=scope.trade_generation,
        primary_side=scope.primary_side,
        main_state=S8_HEDGE_CYCLE_ACTIVE,
        state_revision=int(preview.get("revision") or 0),
        correlation_id="dashboard-worker-fill",
        lifecycle_confirmation_eligible=True,
    )
    for row in worker_results or []:
        event = map_worker_row_to_fill_event(row, scope=scope)
        if event is None:
            continue
        if event.kind == ConfirmedFillKind.HEDGE_OPEN_FILL and offset and not event.signed_close_rest_offset_pct:
            event = ConfirmedFillEvent(
                kind=event.kind,
                correlation_id=event.correlation_id,
                trade_generation=event.trade_generation,
                live_setup_id=event.live_setup_id,
                fill_seq=event.fill_seq,
                executed_price=event.executed_price,
                executed_qty=event.executed_qty,
                order_id=event.order_id,
                live_line_ref=event.live_line_ref,
                order_link_id=event.order_link_id,
                signed_close_rest_offset_pct=offset,
            )
        outcome = _LIFECYCLE.on_confirmed_fill(
            event,
            scope=scope,
            preview=preview,
            session_doc=session_doc,
            state_view=state_view,
            profile=profile,
            precision=precision,
        )
        applied.append(
            {
                "kind": event.kind.value,
                "applied": outcome.applied,
                "blockers": list(outcome.blockers),
                "details": dict(outcome.details),
            }
        )
    return {"events": applied, "trading_box_v2": build_trading_box_v2(preview, session_doc=session_doc)}