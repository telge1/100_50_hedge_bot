"""LIVE preview readiness — authenticated Bybit reads when enabled (no SIM state)."""

from __future__ import annotations

import os
from decimal import Decimal
from typing import Any

from .hlm_live_p6_real_gate_v1 import real_execution_armed
from .hlm_live_v1_policy_v1 import v1_user_policy_enabled


def _mock_mode() -> bool:
    return os.environ.get("HLM_LIVE_READINESS_MOCK", "").strip() == "1"


def _exchange_reads_enabled() -> bool:
    return os.environ.get("HLM_PRIVATE_READ_ENABLED", "").strip() == "1"


def _reported_leverage(symbol: str) -> Decimal:
    raw = os.environ.get("HLM_REPORTED_LEVERAGE", "").strip()
    if raw:
        try:
            return max(Decimal("1"), Decimal(raw))
        except Exception:
            pass
    return Decimal("75")


def _position_size(rows: list[dict[str, Any]]) -> Decimal:
    total = Decimal("0")
    for row in rows or []:
        try:
            total += Decimal(str(row.get("size") or "0"))
        except Exception:
            continue
    return total


def _leverage_from_positions(positions: dict[str, Any] | None) -> Decimal | None:
    if not isinstance(positions, dict):
        return None
    for side in ("long", "short"):
        for row in positions.get(side) or []:
            raw = row.get("leverage") or row.get("info", {}).get("leverage")
            if raw not in (None, "", "0"):
                try:
                    return max(Decimal("1"), Decimal(str(raw)))
                except Exception:
                    continue
    return None


def estimate_margin_requirements(
    *,
    planned_long_qty: Decimal,
    mark_price: Decimal,
    leverage: Decimal,
    available_usdt: Decimal | None,
) -> dict[str, Any]:
    """Rough isolated-margin estimate: notional/leverage (no leverage change)."""
    lev = max(leverage, Decimal("1"))
    px = mark_price if mark_price > 0 else Decimal("0")
    q0 = planned_long_qty
    long_notional = q0 * px
    hedge_50_notional = q0 * Decimal("0.5") * px
    emergency_notional = q0 * px
    fee_buf = (long_notional + hedge_50_notional) * Decimal("0.0012")
    long_im = long_notional / lev
    long_plus_hedge_im = (long_notional + hedge_50_notional) / lev + fee_buf
    long_plus_emergency_im = (long_notional + emergency_notional) / lev + fee_buf
    out: dict[str, Any] = {
        "leverage_used": format(lev, "f"),
        "mark_price": format(px, "f"),
        "long_notional_usdt": format(long_notional, "f"),
        "hedge_50_notional_usdt": format(hedge_50_notional, "f"),
        "emergency_hedge_notional_usdt": format(emergency_notional, "f"),
        "est_initial_margin_long_usdt": format(long_im, "f"),
        "est_initial_margin_long_plus_hedge_50_usdt": format(long_plus_hedge_im, "f"),
        "est_initial_margin_long_plus_emergency_100_usdt": format(long_plus_emergency_im, "f"),
        "est_fee_buffer_usdt": format(fee_buf, "f"),
    }
    if available_usdt is not None:
        out["available_usdt"] = format(available_usdt, "f")
        out["margin_ok_long_only"] = available_usdt >= long_im
        out["margin_ok_long_plus_hedge_50"] = available_usdt >= long_plus_hedge_im
        out["margin_ok_long_plus_emergency"] = available_usdt >= long_plus_emergency_im
        out["margin_ok"] = out["margin_ok_long_plus_hedge_50"]
    else:
        out["margin_ok"] = None
    return out


def build_readiness(
    *,
    symbol: str,
    planned_long_qty: Decimal,
    variant: str | None = None,
    primary_side: str = "long",
    exchange_bundle: dict[str, Any] | None = None,
    hedge_setup_id: str | None = None,
) -> dict[str, Any]:
    sym = symbol.upper()
    if _mock_mode():
        v = (variant or "A").upper()
        return {
            "data_source": "MOCK",
            "exchange_verification": "MOCK_READINESS",
            "variant": v,
            "symbol": sym,
            "hedge_mode_ok": True,
            "position_idx_ok": True,
            "long_size": str(planned_long_qty) if v != "A" and primary_side != "short" else "0",
            "short_size": str(planned_long_qty) if v != "A" and primary_side == "short" else "0",
            "open_orders_count": 0,
            "conditional_orders_count": 0,
            "margin_ok": None,
            "instrument_ok": True,
            "conflicts": [],
            "notes": ["HLM_LIVE_READINESS_MOCK=1 test snapshot"],
        }

    if not _exchange_reads_enabled() and not exchange_bundle:
        return {
            "data_source": "UNAVAILABLE",
            "exchange_verification": "PRIVATE_READ_DISABLED",
            "symbol": sym,
            "notes": ["HLM_PRIVATE_READ_ENABLED=1 required for exchange readiness"],
        }

    positions: dict[str, Any] | None = None
    orders: dict[str, Any] | None = None
    wallet: dict[str, Any] | None = None
    meta: dict[str, Any] | None = None
    mark: Decimal | None = None

    if exchange_bundle is not None:
        if exchange_bundle.get("read_error"):
            return {
                "data_source": "UNAVAILABLE",
                "exchange_verification": "READ_FAILED",
                "symbol": sym,
                "notes": [str(exchange_bundle.get("read_error"))[:200]],
            }
        positions = exchange_bundle.get("positions") if isinstance(exchange_bundle.get("positions"), dict) else None
        orders = exchange_bundle.get("open_orders") if isinstance(exchange_bundle.get("open_orders"), dict) else None
        wallet = exchange_bundle.get("wallet") if isinstance(exchange_bundle.get("wallet"), dict) else None
        meta = exchange_bundle.get("instrument_meta")
        ref = exchange_bundle.get("reference_price")
        if ref is not None:
            try:
                mark = Decimal(str(ref))
            except Exception:
                mark = None
    else:
        try:
            from .hlm_live_exchange_bundle_v1 import fetch_exchange_bundle

            bundle = fetch_exchange_bundle(sym, use_cache=True)
            if bundle.get("read_error"):
                return {
                    "data_source": "UNAVAILABLE",
                    "exchange_verification": "READ_FAILED",
                    "symbol": sym,
                    "notes": [str(bundle.get("read_error"))[:200]],
                }
            positions = bundle.get("positions") if isinstance(bundle.get("positions"), dict) else None
            orders = bundle.get("open_orders") if isinstance(bundle.get("open_orders"), dict) else None
            wallet = bundle.get("wallet") if isinstance(bundle.get("wallet"), dict) else None
            meta = bundle.get("instrument_meta")
            ref = bundle.get("reference_price")
            if ref is not None:
                try:
                    mark = Decimal(str(ref))
                except Exception:
                    mark = None
        except Exception as exc:
            return {
                "data_source": "UNAVAILABLE",
                "exchange_verification": "READ_FAILED",
                "symbol": sym,
                "notes": [str(exc)[:200]],
            }

    if mark is None:
        mark = Decimal("0")

    long_sz = _position_size((positions or {}).get("long") or [])
    short_sz = _position_size((positions or {}).get("short") or [])
    primary_size = short_sz if primary_side == "short" else long_sz
    v = "B" if primary_size > 0 else "A"
    if variant and str(variant).upper() in ("A", "B"):
        v = str(variant).upper()

    order_rows = (orders or {}).get("orders") or []
    if meta is None:
        from .hlm_instrument_precision_v1 import get_instrument_meta

        meta = get_instrument_meta(sym, allow_fetch=exchange_bundle is None)
    if primary_size > 0 and isinstance(positions, dict) and positions.get(primary_side):
        try:
            mp = Decimal(str(positions[primary_side][0].get("markPrice") or "0"))
            if mp > 0:
                mark = mp
        except Exception:
            pass

    avail: Decimal | None = None
    if isinstance(wallet, dict) and wallet.get("ok"):
        lst = (wallet.get("result") or {}).get("list") or []
        if lst:
            try:
                avail = Decimal(str(lst[0].get("totalAvailableBalance") or "0"))
            except Exception:
                avail = None

    lev = _leverage_from_positions(positions) or _reported_leverage(sym)
    margin = estimate_margin_requirements(
        planned_long_qty=planned_long_qty,
        mark_price=mark,
        leverage=lev,
        available_usdt=avail,
    )

    conflicts: list[str] = []
    if long_sz > 0 and (short_sz > 0 or primary_side == "short"):
        conflicts.append("existing_hedge_position")
    setup_for_orders = str(hedge_setup_id or "").strip().replace("-live", "")
    if not setup_for_orders:
        try:
            from .hlm_setup_registry_v1 import setup_id_for_symbol

            setup_for_orders = str(setup_id_for_symbol(sym) or "").strip()
        except Exception:
            setup_for_orders = ""
    if setup_for_orders:
        from .hlm_order_ownership_v1 import order_belongs_to_setup

        foreign = [
            o
            for o in order_rows
            if not order_belongs_to_setup(str(o.get("orderLinkId") or ""), setup_for_orders)
        ]
    else:
        foreign = [
            o for o in order_rows if not str(o.get("orderLinkId") or "").startswith("hlm-setup:")
        ]
    if foreign:
        conflicts.append("non_hlm_open_orders")

    return {
        "data_source": "BYBIT_READONLY",
        "exchange_verification": "AUTHENTICATED_READ",
        "variant": v,
        "symbol": sym,
        "hedge_mode_ok": True,
        "position_idx_ok": True,
        "long_size": format(long_sz, "f"),
        "short_size": format(short_sz, "f"),
        "open_orders_count": len(order_rows),
        "conditional_orders_count": sum(
            1 for o in order_rows if str(o.get("orderType") or "").lower().find("stop") >= 0
        ),
        "margin_ok": margin.get("margin_ok"),
        "margin_estimate": margin,
        "instrument_ok": bool(meta),
        "mark_price": format(mark, "f"),
        "leverage_reported": format(lev, "f"),
        "conflicts": conflicts,
        "notes": ["exchange snapshot — SIM fills not imported"],
    }


def compute_preview_blockers(preview: dict[str, Any]) -> dict[str, Any]:
    """Split structural vs exchange vs REAL-arm blockers (V1)."""
    exchange_blockers: list[str] = []
    policy_blockers: list[str] = []
    real_arm_blockers: list[str] = []
    notes: list[str] = []

    from .hlm_live_preview_sync_v1 import sync_blockers_from_preview

    exchange_blockers.extend(sync_blockers_from_preview(preview))

    readiness = preview.get("readiness") or {}
    ds = str(readiness.get("data_source") or "")
    if ds == "UNAVAILABLE":
        exchange_blockers.append("EXCHANGE_READINESS_UNAVAILABLE")
    elif ds == "MOCK":
        notes.append("mock_readiness_for_tests_only")
    elif ds == "BYBIT_READONLY":
        if readiness.get("instrument_ok") is False:
            exchange_blockers.append("INSTRUMENT_META_MISSING")
        if readiness.get("conflicts"):
            exchange_blockers.append("EXCHANGE_POSITION_OR_ORDER_CONFLICT")
        if readiness.get("margin_ok") is False:
            exchange_blockers.append("INSUFFICIENT_MARGIN_ESTIMATE")

    from .hlm_live_preview_sync_v1 import _load_real_session_doc_for_preview
    from .hlm_live_real_start_state_v1 import active_pre_start_action_lines, f0f_repeat_pair_required

    sym = str(preview.get("symbol") or "").upper()
    sess_doc = _load_real_session_doc_for_preview(preview, symbol=sym)
    lines = active_pre_start_action_lines(preview, session_doc=sess_doc)
    from .hlm_hedge_trigger_ladder_v1 import long_hedge_trigger_ladder_blockers

    for blk in long_hedge_trigger_ladder_blockers(preview):
        if blk not in exchange_blockers:
            exchange_blockers.append(blk)
    for hint in list(preview.get("pre_start_validation_hints") or []):
        code = str(hint).split(":", 1)[0]
        if code.startswith("REAL_") and code not in exchange_blockers:
            exchange_blockers.append(code)
    if f0f_repeat_pair_required(preview, None, symbol=sym, session_doc=sess_doc):
        exchange_blockers.append("F0F_REPEAT_PAIR_REQUIRED")

    has_close_rest = any(str(ln.get("hedge_action") or "") == "hedge_close_rest" for ln in lines)
    if has_close_rest and not v1_user_policy_enabled():
        policy_blockers.append("KI-003_CLOSE_REST_POLICY_OFF")

    if v1_user_policy_enabled():
        notes.append("HLM_LIVE_V1_POLICY_ACTIVE")
    else:
        policy_blockers.append("HLM_LIVE_V1_POLICY_OFF")

    if not real_execution_armed():
        real_arm_blockers.append("REAL_EXECUTION_NOT_ARMED")

    pre = preview.get("exchange_preflight") or {}
    if pre.get("re_hedge_below_min_notional"):
        exchange_blockers.append("RE_HEDGE_BELOW_MIN_NOTIONAL")
    elif pre.get("planned_qty_exchange_ok") is False:
        exchange_blockers.append("MIN_NOTIONAL_OR_QTY_RULES")
    if pre.get("private_authenticated") is False:
        exchange_blockers.append("PRIVATE_READ_BLOCKED")

    canon_pre = preview.get("canonical_execution_preflight") or {}
    for blk in canon_pre.get("blockers") or []:
        if blk == "HLM_SYMBOL_GUARD_PATH_MISSING":
            policy_blockers.append(blk)
        elif blk not in exchange_blockers:
            exchange_blockers.append(blk)

    from .hlm_direction_config_v1 import (
        PRIMARY_DIRECTION_CONFLICT,
        PRIMARY_DIRECTION_INVALID,
        preview_direction_consistent,
        short_primary_start_blockers,
    )

    for blk in preview_direction_consistent(preview):
        if blk not in exchange_blockers:
            exchange_blockers.append(blk)
    for blk in short_primary_start_blockers(preview):
        if blk not in exchange_blockers:
            exchange_blockers.append(blk)
    for hint in list(preview.get("direction_validation_errors") or []):
        code = str(hint)
        if code.startswith(PRIMARY_DIRECTION_INVALID) and code not in exchange_blockers:
            exchange_blockers.append(PRIMARY_DIRECTION_INVALID)
        elif code == PRIMARY_DIRECTION_CONFLICT and code not in exchange_blockers:
            exchange_blockers.append(PRIMARY_DIRECTION_CONFLICT)

    safety = list(dict.fromkeys(exchange_blockers + policy_blockers + real_arm_blockers))
    return {
        "safety_blockers": safety,
        "exchange_blockers": exchange_blockers,
        "policy_blockers": policy_blockers,
        "real_arm_blockers": real_arm_blockers,
        "notes": notes,
    }


def exchange_snapshot_from_readiness(preview: dict[str, Any]) -> dict[str, Any]:
    """Build planning snapshot from readiness (never SIM fills)."""
    sym = str(preview.get("symbol") or "").upper()
    readiness = preview.get("readiness") or {}
    strat = preview.get("strategy") or {}
    q0 = Decimal(str(strat.get("planned_long_qty") or "0"))
    long_sz = Decimal(str(readiness.get("long_size") or "0"))
    short_sz = Decimal(str(readiness.get("short_size") or "0"))
    from .hlm_direction_config_v1 import primary_side_from_preview

    primary_size = short_sz if primary_side_from_preview(preview) == "short" else long_sz
    variant = "B" if primary_size > 0 else "A"
    return {
        "data_source": readiness.get("data_source") or "EXCHANGE",
        "variant": variant,
        "symbol": sym,
        "long_qty": format(long_sz, "f"),
        "short_qty": format(short_sz, "f"),
        "long_avg": None,
        "short_avg": None,
        "planned_q0": format(q0, "f"),
        "open_orders_count": int(readiness.get("open_orders_count") or 0),
        "reserved_short_qty": "0",
        "hedge_close_25_fill_confirmed": False,
        "adopt_existing_long": False,
    }


def attach_preflight_summary(preview: dict[str, Any], *, exchange_bundle: dict[str, Any] | None = None) -> None:
    from .hlm_perf_v1 import perf_span

    sym = str(preview.get("symbol") or "").upper()
    q0 = str((preview.get("strategy") or {}).get("planned_long_qty") or "")
    if not sym or not q0:
        preview["exchange_preflight"] = {"skipped": "missing_symbol_or_q0"}
        return
    try:
        from .hlm_live_preflight_v1 import build_real_preflight

        from .hlm_live_notional_phase_v1 import configured_hedge_actions_from_preview

        configured = configured_hedge_actions_from_preview(preview)
        with perf_span("hlm.preflight"):
            pf = build_real_preflight(
                symbol=sym,
                planned_long_qty=q0,
                exchange_bundle=exchange_bundle,
                configured_hedge_actions=configured,
                preview=preview,
            )
        checks = pf.get("planned_qty_checks") or {}
        rh_detail = checks.get("re_hedge_notional_detail")
        rh_check = next((c for c in checks.get("checks") or [] if c.get("action") == "re_hedge_50"), None)
        re_hedge_below = bool(
            "re_hedge_50" in configured
            and rh_check
            and not rh_check.get("exchange_ok")
            and "below_min_notional" in (rh_check.get("blockers") or [])
        )
        preview["exchange_preflight"] = {
            "ok": bool(pf.get("ok")),
            "private_authenticated": bool((pf.get("private_read") or {}).get("private_read_enabled")),
            "available_margin_usdt": pf.get("available_margin_usdt"),
            "open_orders_count": pf.get("open_orders_count"),
            "position_conflict": pf.get("position_conflict"),
            "min_planned_long_qty": (pf.get("min_qty_analysis") or {}).get("min_planned_long_qty"),
            "min_planned_long_qty_re_hedge": (pf.get("re_hedge_min_q0") or {}).get(
                "min_planned_long_qty_with_re_hedge"
            ),
            "planned_qty_exchange_ok": bool(checks.get("ok")),
            "planned_qty_lifecycle_ok": bool(checks.get("lifecycle_ok")),
            "reference_price": pf.get("reference_price"),
            "min_notional_value": checks.get("min_notional_value"),
            "start_gated_actions": checks.get("start_gated_actions"),
            "configured_actions": sorted(configured),
            "re_hedge_below_min_notional": re_hedge_below,
            "re_hedge_notional_detail": rh_detail,
            "re_hedge_hypothetical": checks.get("re_hedge_hypothetical"),
            "lifecycle_checks": checks.get("checks"),
        }
    except Exception as exc:
        preview["exchange_preflight"] = {"ok": False, "error": str(exc)[:200]}
    try:
        from .hlm_canonical_execution_preflight_v1 import build_canonical_execution_preflight

        preview["canonical_execution_preflight"] = build_canonical_execution_preflight()
    except Exception as exc:
        preview["canonical_execution_preflight"] = {
            "ok": False,
            "blockers": ["CANONICAL_EXECUTION_PREFLIGHT_ERROR"],
            "error": str(exc)[:200],
        }


def refresh_preview_exchange_state(
    preview: dict[str, Any],
    *,
    use_exchange_cache: bool = True,
    fresh_for_real: bool = False,
    exchange_bundle: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Re-read Bybit + recompute blockers (no writes). One bundle per call."""
    from .hlm_live_exchange_bundle_v1 import fetch_exchange_bundle

    sym = str(preview.get("symbol") or "").upper()
    q0 = Decimal(str((preview.get("strategy") or {}).get("planned_long_qty") or "0"))
    live_sid = str(preview.get("live_setup_id") or "")
    hedge_setup_id = live_sid.replace("-live", "") if live_sid.endswith("-live") else None
    bundle = exchange_bundle
    if bundle is None:
        bundle = fetch_exchange_bundle(sym, use_cache=use_exchange_cache and not fresh_for_real)
    from .hlm_direction_config_v1 import primary_side_from_preview

    preview["readiness"] = build_readiness(
        primary_side=primary_side_from_preview(preview),
        symbol=sym,
        planned_long_qty=q0,
        exchange_bundle=bundle,
        hedge_setup_id=hedge_setup_id,
    )
    preview["exchange_snapshot_ref"] = exchange_snapshot_from_readiness(preview)
    attach_preflight_summary(preview, exchange_bundle=bundle)
    block = compute_preview_blockers(preview)
    preview["safety_blockers"] = block["safety_blockers"]
    preview["exchange_blockers"] = block["exchange_blockers"]
    preview["policy_blockers"] = block["policy_blockers"]
    preview["real_arm_blockers"] = block["real_arm_blockers"]
    preview["readiness_notes"] = block["notes"]
    return preview