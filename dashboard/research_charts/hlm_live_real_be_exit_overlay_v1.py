"""REAL combined BE + confirmed trading-stop overlays (canonical hlm_exit kinds)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_combined_be_v1 import compute_combined_be
from .hlm_exit_overlays_v1 import build_exit_overlay_payloads, overlay_id
from .hlm_instrument_precision_v1 import format_be_display_price
from .hlm_live_drawing_ownership_release_v1 import HLM_REAL_OWNER
from .hlm_live_entry_fill_authority_v1 import authoritative_short_entry_fill_price
from .hlm_live_real_exit_leg_v1 import leg_is_exchange_confirmed


def _hedge_setup_id(setup_id: str) -> str:
    return setup_id.replace("-live", "")


def _confirmed_snapshot_leg_qty(session: dict[str, Any], leg: str) -> Decimal | None:
    """Authoritative exchange snapshot qty when confirmed (includes zero)."""
    snap = session.get("confirmed_position_snapshot") or {}
    if str(snap.get("status") or "").lower() != "confirmed":
        return None
    key = f"{leg}_qty"
    if key not in snap and snap.get(key) is None:
        return None
    try:
        return Decimal(str(snap.get(key) or "0"))
    except Exception:
        return Decimal("0")


def _short_qty(session: dict[str, Any]) -> Decimal:
    snap_q = _confirmed_snapshot_leg_qty(session, "short")
    if snap_q is not None:
        return snap_q
    try:
        return Decimal(str((session.get("hedge_lifecycle_p1hfg") or {}).get("hedge_cum_filled_qty") or "0"))
    except Exception:
        return Decimal("0")


def _long_qty(session: dict[str, Any]) -> Decimal:
    snap_q = _confirmed_snapshot_leg_qty(session, "long")
    if snap_q is not None:
        return snap_q
    try:
        return Decimal(str((session.get("confirmed_position_snapshot") or {}).get("long_qty") or "0"))
    except Exception:
        return Decimal("0")


def _accounting_from_session(session: dict[str, Any], *, hedge_setup_id: str, symbol: str) -> Any:
    from .hlm_setup_ledger_v1 import HlmAccountingState

    sym = symbol.upper()
    snap = session.get("confirmed_position_snapshot") or {}
    lc = session.get("hedge_lifecycle_p1hfg") or {}
    long_q = _confirmed_snapshot_leg_qty(session, "long")
    short_q = _confirmed_snapshot_leg_qty(session, "short")
    if long_q is None:
        try:
            long_q = Decimal(str(snap.get("long_qty") or "0"))
        except Exception:
            long_q = Decimal("0")
    if short_q is None:
        try:
            short_q = Decimal(str(snap.get("short_qty") or lc.get("hedge_cum_filled_qty") or "0"))
        except Exception:
            short_q = Decimal("0")
    long_avg = snap.get("long_avg")
    short_avg = snap.get("short_avg")
    fees = snap.get("fees_paid") or session.get("fees_paid") or "0"
    realized = snap.get("realized_gross_pnl") or "0"
    funding = snap.get("funding_net") or "0"
    return HlmAccountingState(
        hedge_setup_id=hedge_setup_id,
        symbol=sym,
        original_main_position_qty=long_q if long_q > 0 else None,
        long_qty=long_q,
        long_avg=Decimal(str(long_avg)) if long_avg not in (None, "") else None,
        short_qty=short_q,
        short_avg=Decimal(str(short_avg)) if short_avg not in (None, "") else None,
        realized_gross_pnl=Decimal(str(realized)),
        fees_paid=Decimal(str(fees)),
        funding_net=Decimal(str(funding)),
        fill_count=int(snap.get("fill_count") or session.get("fill_count") or 0),
        ledger_revision=str(snap.get("ledger_revision") or ""),
        data_source="REAL_SESSION",
        accounting_status="ok",
    )


def combined_be_for_real_session(
    session: dict[str, Any],
    *,
    hedge_setup_id: str,
    symbol: str,
) -> dict[str, Any] | None:
    accounting = _accounting_from_session(session, hedge_setup_id=hedge_setup_id, symbol=symbol)
    if accounting.long_qty <= 0 and accounting.short_qty <= 0:
        return None
    be = compute_combined_be(accounting, None, calculated_at="real")
    if be.calculation_status != "ok" or be.price is None:
        return be.to_dict()
    return be.to_dict()


def confirmed_exit_price(session: dict[str, Any], leg: str) -> str | None:
    row = (session.get("exit_legs") or {}).get(leg) or {}
    if not leg_is_exchange_confirmed(row):
        return None
    px = row.get("exchange_confirmed_price") or row.get("confirmed_price")
    return str(px) if px not in (None, "") else None


def build_real_short_entry_overlay(
    *,
    symbol: str,
    setup_id: str,
    session: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not session or not session.get("real_session_active"):
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.CHART,
                event_name='real_entry_overlay_decision',
                message='real entry overlay decision',
                decision="suppressed",
                inputs={
                            "symbol": symbol,
                            "live_setup_id": setup_id,
                            "overlay_kind": 'short_entry',
                            "trade_generation":
                                (session or {}).get("trade_generation"),
                            "primary_side":
                                (session or {}).get("primary_side"),
                        },
                result={
                            "branch": "if: not session or not session.get('real_session_active')",
                            "real_session_active":
                                (session or {}).get("real_session_active"),
                            "entry_submit_status":
                                (session or {}).get("entry_submit_status"),
                            "confirmed_position_status":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("status"),
                            "confirmed_long_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("long_qty"),
                            "confirmed_short_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("short_qty"),
                            "resolved_price": str(locals().get("px")),
                            "resolved_quantity": str(locals().get("qty")),
                            "draggable": locals().get("draggable"),
                            "order_id": locals().get("oid"),
                            "pending": locals().get("pending"),
                            "order_open": locals().get("order_open"),
                        },
            )
        except Exception:
            pass
        return None
    qty = _short_qty(session)
    if qty <= 0:
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.CHART,
                event_name='real_entry_overlay_decision',
                message='real entry overlay decision',
                decision="suppressed",
                inputs={
                            "symbol": symbol,
                            "live_setup_id": setup_id,
                            "overlay_kind": 'short_entry',
                            "trade_generation":
                                (session or {}).get("trade_generation"),
                            "primary_side":
                                (session or {}).get("primary_side"),
                        },
                result={
                            "branch": 'if: qty <= 0',
                            "real_session_active":
                                (session or {}).get("real_session_active"),
                            "entry_submit_status":
                                (session or {}).get("entry_submit_status"),
                            "confirmed_position_status":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("status"),
                            "confirmed_long_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("long_qty"),
                            "confirmed_short_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("short_qty"),
                            "resolved_price": str(locals().get("px")),
                            "resolved_quantity": str(locals().get("qty")),
                            "draggable": locals().get("draggable"),
                            "order_id": locals().get("oid"),
                            "pending": locals().get("pending"),
                            "order_open": locals().get("order_open"),
                        },
            )
        except Exception:
            pass
        return None
    px = authoritative_short_entry_fill_price(session)
    if not px:
        snap = session.get("confirmed_position_snapshot") or {}
        px = snap.get("short_avg")
    if not px:
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.CHART,
                event_name='real_entry_overlay_decision',
                message='real entry overlay decision',
                decision="suppressed",
                inputs={
                            "symbol": symbol,
                            "live_setup_id": setup_id,
                            "overlay_kind": 'short_entry',
                            "trade_generation":
                                (session or {}).get("trade_generation"),
                            "primary_side":
                                (session or {}).get("primary_side"),
                        },
                result={
                            "branch": 'if: not px',
                            "real_session_active":
                                (session or {}).get("real_session_active"),
                            "entry_submit_status":
                                (session or {}).get("entry_submit_status"),
                            "confirmed_position_status":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("status"),
                            "confirmed_long_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("long_qty"),
                            "confirmed_short_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("short_qty"),
                            "resolved_price": str(locals().get("px")),
                            "resolved_quantity": str(locals().get("qty")),
                            "draggable": locals().get("draggable"),
                            "order_id": locals().get("oid"),
                            "pending": locals().get("pending"),
                            "order_open": locals().get("order_open"),
                        },
            )
        except Exception:
            pass
        return None
    try:
        lpx = float(px)
    except (TypeError, ValueError):
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.CHART,
                event_name='real_entry_overlay_decision',
                message='real entry overlay decision',
                decision="suppressed",
                inputs={
                            "symbol": symbol,
                            "live_setup_id": setup_id,
                            "overlay_kind": 'short_entry',
                            "trade_generation":
                                (session or {}).get("trade_generation"),
                            "primary_side":
                                (session or {}).get("primary_side"),
                        },
                result={
                            "branch": 'exception_handler',
                            "real_session_active":
                                (session or {}).get("real_session_active"),
                            "entry_submit_status":
                                (session or {}).get("entry_submit_status"),
                            "confirmed_position_status":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("status"),
                            "confirmed_long_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("long_qty"),
                            "confirmed_short_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("short_qty"),
                            "resolved_price": str(locals().get("px")),
                            "resolved_quantity": str(locals().get("qty")),
                            "draggable": locals().get("draggable"),
                            "order_id": locals().get("oid"),
                            "pending": locals().get("pending"),
                            "order_open": locals().get("order_open"),
                        },
            )
        except Exception:
            pass
        return None
    if lpx <= 0:
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.CHART,
                event_name='real_entry_overlay_decision',
                message='real entry overlay decision',
                decision="suppressed",
                inputs={
                            "symbol": symbol,
                            "live_setup_id": setup_id,
                            "overlay_kind": 'short_entry',
                            "trade_generation":
                                (session or {}).get("trade_generation"),
                            "primary_side":
                                (session or {}).get("primary_side"),
                        },
                result={
                            "branch": 'if: lpx <= 0',
                            "real_session_active":
                                (session or {}).get("real_session_active"),
                            "entry_submit_status":
                                (session or {}).get("entry_submit_status"),
                            "confirmed_position_status":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("status"),
                            "confirmed_long_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("long_qty"),
                            "confirmed_short_qty":
                                ((session or {}).get(
                                    "confirmed_position_snapshot"
                                ) or {}).get("short_qty"),
                            "resolved_price": str(locals().get("px")),
                            "resolved_quantity": str(locals().get("qty")),
                            "draggable": locals().get("draggable"),
                            "order_id": locals().get("oid"),
                            "pending": locals().get("pending"),
                            "order_open": locals().get("order_open"),
                        },
            )
        except Exception:
            pass
        return None
    sid = _hedge_setup_id(setup_id)
    sym = symbol.upper()
    coin = sym[:-4] if sym.endswith("USDT") else sym
    tg = session.get("trade_generation")
    label = f"SHORT ENTRY | {format(qty, 'f')} {coin}"
    if tg is not None:
        label = f"{label} · gen {tg}"
    try:
        from hlm.observability import ComponentId, log_decision
        log_decision(
            ComponentId.CHART,
            event_name='real_entry_overlay_decision',
            message='real entry overlay decision',
            decision="rendered",
            inputs={
                        "symbol": symbol,
                        "live_setup_id": setup_id,
                        "overlay_kind": 'short_entry',
                        "trade_generation":
                            (session or {}).get("trade_generation"),
                        "primary_side":
                            (session or {}).get("primary_side"),
                    },
            result={
                        "branch": 'function_return',
                        "real_session_active":
                            (session or {}).get("real_session_active"),
                        "entry_submit_status":
                            (session or {}).get("entry_submit_status"),
                        "confirmed_position_status":
                            ((session or {}).get(
                                "confirmed_position_snapshot"
                            ) or {}).get("status"),
                        "confirmed_long_qty":
                            ((session or {}).get(
                                "confirmed_position_snapshot"
                            ) or {}).get("long_qty"),
                        "confirmed_short_qty":
                            ((session or {}).get(
                                "confirmed_position_snapshot"
                            ) or {}).get("short_qty"),
                        "resolved_price": str(locals().get("px")),
                        "resolved_quantity": str(locals().get("qty")),
                        "draggable": locals().get("draggable"),
                        "order_id": locals().get("oid"),
                        "pending": locals().get("pending"),
                        "order_open": locals().get("order_open"),
                    },
        )
    except Exception:
        pass
    return {
        "id": overlay_id(sid, "short_entry_real"),
        "type": "line",
        "kind": "horizontal",
        "symbol": sym,
        "price": lpx,
        "label_text": label,
        "axis_price_label": str(px),
        "style": {"color": "#c62828", "width": 2, "line_style": "solid", "opacity": 1.0},
        "metadata": {
            "hlm_system": True,
            "hlm_exit_kind": "short_entry_real",
            "hedge_setup_id": sid,
            "owner": HLM_REAL_OWNER,
            "locked": True,
            "draggable": False,
            "hit_test": False,
            "drag_handler": None,
            "position_qty": format(qty, "f"),
            "entry_avg": str(px),
            "trade_generation": tg,
            "representation": "position_reference",
        },
        "visible": True,
    }


def _enrich_real_exit_overlay(row: dict[str, Any], *, session: dict[str, Any], leg: str | None) -> dict[str, Any]:
    meta = dict(row.get("metadata") or {})
    meta["owner"] = HLM_REAL_OWNER
    meta["representation"] = "hlm_exit_overlay"
    meta["data_source"] = "HLM_LIVE_REAL"
    meta["trade_generation"] = session.get("trade_generation")
    if leg in ("long_tp", "short_sl", "short_tp", "long_sl"):
        meta["position_idx"] = {
            "long_tp": 1,
            "long_sl": 1,
            "short_tp": 2,
            "short_sl": 2,
        }.get(str(leg), meta.get("position_idx"))
        bind = (session.get("exit_legs") or {}).get(leg) or {}
        meta["confirmation_status"] = bind.get("confirmation_status") or bind.get("sync_status")
        meta["manual_override"] = (session.get("manual_exit_overrides") or {}).get(leg)
        if leg in ("long_tp", "long_sl"):
            meta["position_qty"] = format(_long_qty(session), "f")
        else:
            meta["position_qty"] = format(_short_qty(session), "f")
        if meta.get("draggable") is not False:
            meta["drag_handler"] = leg
    out = dict(row)
    out["metadata"] = meta
    return out


def append_real_be_exit_overlays(
    overlays: list[dict[str, Any]],
    *,
    symbol: str,
    setup_id: str,
    session: dict[str, Any],
) -> list[dict[str, Any]]:
    sid = _hedge_setup_id(setup_id)
    sym = symbol.upper()
    from .hlm_live_real_exit_lifecycle_v1 import direction_profile_for_real

    profile = direction_profile_for_real(session, None)
    tp_leg = profile.dynamic_primary_tp_exit_leg_key
    sl_leg = profile.dynamic_hedge_sl_exit_leg_key
    replace_kinds = frozenset(
        {"combined_be", "long_tp", "short_sl", "short_tp", "long_sl", "short_entry_real"}
    )
    out = [o for o in overlays if str((o.get("metadata") or {}).get("hlm_exit_kind") or "") not in replace_kinds]
    short_open = _short_qty(session) > 0
    long_open = _long_qty(session) > 0
    dynamic = bool(session.get("dynamic_exits_armed"))
    be_doc = (
        combined_be_for_real_session(session, hedge_setup_id=sid, symbol=sym)
        if dynamic or short_open or long_open
        else None
    )
    be_price = (be_doc or {}).get("price") if be_doc else None
    primary_tp = confirmed_exit_price(session, tp_leg)
    hedge_sl = confirmed_exit_price(session, sl_leg) if (
        short_open if sl_leg == "short_sl" else long_open
    ) else None
    rows: list[dict[str, Any]] = []
    if dynamic and be_price:
        be_disp = format_be_display_price(sym, be_price) or be_price
        kwargs: dict[str, Any] = {
            "hedge_setup_id": sid,
            "symbol": sym,
            "combined_be_price": str(be_disp),
            "short_open": short_open,
            "long_open": long_open,
            "selected": None,
            "profile": profile,
        }
        if profile.is_long_primary():
            kwargs["long_tp_price"] = primary_tp
            kwargs["short_sl_price"] = hedge_sl
        else:
            kwargs["short_tp_price"] = primary_tp
            kwargs["long_sl_price"] = hedge_sl
            kwargs["long_tp_price"] = None
            kwargs["short_sl_price"] = None
        rows = build_exit_overlay_payloads(**kwargs)
        rows = [_enrich_real_exit_overlay(r, session=session, leg=(r.get("metadata") or {}).get("hlm_exit_kind")) for r in rows]
    short_entry = build_real_short_entry_overlay(symbol=sym, setup_id=setup_id, session=session)
    if short_entry:
        out.append(short_entry)
    out.extend(rows)
    return out