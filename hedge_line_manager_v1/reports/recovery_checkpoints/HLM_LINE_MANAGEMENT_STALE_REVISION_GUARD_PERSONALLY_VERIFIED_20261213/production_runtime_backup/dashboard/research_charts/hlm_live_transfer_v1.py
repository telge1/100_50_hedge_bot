"""SIM configuration → LIVE preview document (no sim fills)."""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal, InvalidOperation
from typing import Any

from .hlm_hedge_schema_v1 import HEDGE_ACTIONS, HlmHedgeValidationError, is_hedge_hline_metadata
from .hlm_instrument_precision_v1 import round_trade_price
from .hlm_live_order_plan_v1 import build_order_plan_rows
from .hlm_live_readiness_v1 import build_readiness
from .hlm_live_store_v1 import (
    PREVIEW_VERSION,
    _utc,
    load_preview,
    new_live_line_ref,
    new_preview_id,
    preview_path,
    save_preview,
    sim_ledger_path,
    live_setup_id_from_hedge,
)
from .hlm_manual_sim_lab_v1 import ensure_bundle
from .hlm_setup_registry_v1 import setup_id_for_symbol


def _sha256_file(path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def collect_sim_hlines(
    session: Any,
    symbol: str,
    *,
    active_setup_id: str | None = None,
) -> list[dict[str, Any]]:
    """Hedge hlines on chart for preview/rebind (same setup filter as SIM panel list_hedge_lines)."""
    from .hlm_hedge_service_v1 import _hedge_line_visible_for_active_setup

    sym = symbol.upper()
    active = str(active_setup_id or setup_id_for_symbol(sym) or "").strip() or None
    out: list[dict[str, Any]] = []
    for d in session.drawings.get_drawings(sym, include_hidden=True):
        if d.drawing_type != "hline":
            continue
        meta = dict(d.metadata or {})
        if not is_hedge_hline_metadata(meta):
            continue
        if not _hedge_line_visible_for_active_setup(meta, active_setup_id=active):
            continue
        try:
            from .hlm_hedge_overlay_exclusivity_v1 import sim_hline_suppressed_for_canonical_real
            from .hlm_live_preview_sync_v1 import _load_real_session_doc_for_preview
            from .hlm_live_store_v1 import live_setup_id_from_hedge, load_preview, resolve_live_preview_dir

            preview_doc = None
            sess_doc = None
            if active:
                sid = live_setup_id_from_hedge(active)
                preview_doc = load_preview(sym, sid, root=resolve_live_preview_dir())
                sess_doc = _load_real_session_doc_for_preview(preview_doc, symbol=sym)
            if sim_hline_suppressed_for_canonical_real(sess_doc, preview_doc, str(d.drawing_id or ""), meta):
                continue
        except Exception:
            pass
        action = str(meta.get("hedge_action") or "")
        if action not in HEDGE_ACTIONS or action == "main_long_open":
            continue
        did = d.drawing_id
        out.append(
            {
                "sim_drawing_id": did,
                "price": float(d.price) if d.price is not None else None,
                "hedge_action": action,
                "trigger_direction": str(meta.get("trigger_direction") or ""),
                "hlm_repeat_pair": bool(meta.get("hlm_repeat_pair")),
                "owner": str(meta.get("owner") or ""),
            }
        )
    return out


def _parse_planned_qty(body: dict[str, Any], bundle_qty: Decimal | None) -> Decimal:
    raw = body.get("planned_long_qty")
    if raw is not None:
        try:
            q = Decimal(str(raw))
        except (InvalidOperation, ValueError) as exc:
            raise HlmHedgeValidationError("invalid planned_long_qty") from exc
        if q <= 0:
            raise HlmHedgeValidationError("planned_long_qty must be positive")
        return q
    if bundle_qty is not None and bundle_qty > 0:
        return bundle_qty
    raise HlmHedgeValidationError("planned_long_qty required (not inferred from sim remaining size alone)")


def prepare_live_preview(
    session: Any,
    body: dict[str, Any],
    *,
    preview_root,
) -> dict[str, Any]:
    sym = str(body.get("symbol") or "").upper()
    if not sym:
        raise HlmHedgeValidationError("symbol required")
    raw_setup = str(body.get("hedge_setup_id") or setup_id_for_symbol(sym) or f"hlm-{sym.lower()}")
    base_setup = raw_setup.replace("-live", "").replace("-manual-sim", "").strip()
    live_setup_id = live_setup_id_from_hedge(base_setup)

    from .hlm_live_real_session_v1 import real_session_active

    from .hlm_live_pending_entry_v1 import pending_entry_session_active
    from .hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir

    exec_doc = load_real_session(sym, live_setup_id, root=resolve_real_exec_dir()) or {}
    if real_session_active(sym, live_setup_id) or pending_entry_session_active(exec_doc):
        raise HlmHedgeValidationError("real_session_active — SIM transfer blocked")

    force_explicit = body.get("force_refresh")
    force = bool(force_explicit) if force_explicit is not None else False
    existing = load_preview(sym, live_setup_id, root=preview_root)
    if existing and force_explicit is None:
        force = True
    if existing and not force:
        from .hlm_live_preview_sync_v1 import SYNC_SYNCED, prepare_strategy_differs

        sync_st = (existing.get("sync_state") or {}).get("status")
        needs_refresh = sync_st != SYNC_SYNCED or prepare_strategy_differs(existing, body)
        if (
            not needs_refresh
            and str(existing.get("status")) == "PREVIEW"
            and int(existing.get("revision") or 0) >= 1
        ):
            return {
                "ok": True,
                "idempotent": True,
                "preview": existing,
            }
        force = True

    bundle = ensure_bundle(symbol=sym, hedge_setup_id=base_setup)

    sim_path = sim_ledger_path(bundle.sim_setup_id, sym)
    sim_sha = _sha256_file(sim_path)

    from .hlm_direction_config_v1 import (
        apply_direction_metadata_to_preview,
        direction_change_forbidden,
        parse_requested_primary_side,
        preview_direction_consistent,
    )

    if existing:
        imm = direction_change_forbidden(existing, body, session_doc=exec_doc)
        if imm:
            raise HlmHedgeValidationError(imm)
    primary_side, dir_errors = parse_requested_primary_side(body, existing=existing)
    if dir_errors:
        raise HlmHedgeValidationError(dir_errors[0])

    planned_qty = _parse_planned_qty(body, bundle.accounting.original_main_position_qty)
    if bundle.fills:
        pass  # sim history allowed; we do not copy fill content

    entry_type = str(body.get("entry_type") or "Market").strip()
    limit_px = body.get("limit_price")
    if limit_px is not None and str(entry_type).lower() == "limit":
        try:
            limit_px = format(round_trade_price(sym, Decimal(str(limit_px))), "f")
        except Exception:
            limit_px = str(limit_px)

    from .hlm_setup_lane_v1 import live_chart_setup_id

    setup_filter = live_chart_setup_id(base_setup)
    lines_raw = collect_sim_hlines(session, sym, active_setup_id=setup_filter)
    from .hlm_live_entry_preparation_v1 import PREP_ENTRY_ONLY, resolve_preparation_mode
    from .hlm_live_preview_sync_v1 import SYNC_SYNCED, apply_sync_state, assess_preview_sync, build_action_lines_from_chart

    prep_mode = resolve_preparation_mode(body, chart_hedge_line_count=len(lines_raw))
    if prep_mode != PREP_ENTRY_ONLY and not lines_raw:
        raise HlmHedgeValidationError("no hedge action hlines for symbol")

    initial_long_tp_price = None
    for row in lines_raw:
        if row.get("hedge_action") == "initial_long_tp" and row.get("price") is not None:
            initial_long_tp_price = format(round_trade_price(sym, Decimal(str(row["price"]))), "f")
            break

    if prep_mode == PREP_ENTRY_ONLY:
        action_lines: list[dict[str, Any]] = []
    else:
        chart_ctx = existing if existing else {"hedge_setup_id": base_setup}
        action_lines = build_action_lines_from_chart(session, symbol=sym, existing_preview=chart_ctx)
        if existing:
            from .hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir
            from .hlm_prepared_local_drawing_mutation_v1 import prepared_local_configured_price_authority_active
            from .hlm_live_preview_sync_v1 import preserve_prepared_local_configured_prices

            sid0 = str(existing.get("live_setup_id") or live_setup_id)
            doc0 = load_real_session(sym, sid0, root=resolve_real_exec_dir()) if sid0 else {}
            if prepared_local_configured_price_authority_active(existing, session_doc=doc0):
                action_lines = preserve_prepared_local_configured_prices(existing, action_lines)
                strat0 = dict(existing.get("strategy") or {})
                if strat0.get("initial_long_tp_price"):
                    initial_long_tp_price = str(strat0.get("initial_long_tp_price"))
        if not action_lines:
            raise HlmHedgeValidationError("no hedge action hlines for symbol")

    rev = 1
    if existing:
        rev = int(existing.get("revision") or 0) + 1

    readiness = build_readiness(
        symbol=sym,
        planned_long_qty=planned_qty,
        variant=str(body.get("readiness_variant") or "A"),
    )

    order_plan = build_order_plan_rows(action_lines=action_lines, planned_long_qty=planned_qty)

    from .hlm_live_rules_v1 import DYNAMIC_EXIT_RULES

    preview_id = str(existing.get("preview_id") or "") if existing else ""
    if not preview_id:
        preview_id = new_preview_id()

    doc: dict[str, Any] = {
        "preview_version": PREVIEW_VERSION,
        "preview_id": preview_id,
        "live_setup_id": live_setup_id,
        "sim_setup_id": bundle.sim_setup_id,
        "hedge_setup_id": base_setup,
        "symbol": sym,
        "revision": rev,
        "status": "PREVIEW",
        "live_armed": False,
        "execution_locked": True,
        "strategy": {
            "planned_long_qty": format(planned_qty, "f"),
            "entry_type": entry_type,
            "limit_price": str(limit_px) if limit_px is not None else None,
            "limit_price_source": "real_operator" if body.get("limit_price") is not None else None,
            "preparation_mode": prep_mode,
            "max_hedge_pct": 50,
            "initial_long_tp_price": initial_long_tp_price,
            "exit_phase": "initial" if initial_long_tp_price else "dynamic",
        },
        "source_sim_ref": {
            "sim_ledger_path": str(sim_path),
            "sim_ledger_sha256": sim_sha,
            "transfer_at": _utc(),
            "sim_fill_count": len(bundle.fills),
            "note": "sim fills not copied",
        },
        "action_lines": action_lines,
        "order_plan": order_plan,
        "readiness": readiness,
        "safety_blockers": [],
        "exchange_blockers": [],
        "policy_blockers": [],
        "real_arm_blockers": [],
        "dynamic_exit_rules": DYNAMIC_EXIT_RULES,
        "drawing_refs": {
            "sim_unchanged": True,
            "ownership_live_preview": "HLM_LIVE_PREVIEW",
            "mapping": "server_side_action_lines",
        },
        "exchange_writes": 0,
    }
    apply_direction_metadata_to_preview(doc, primary_side)
    doc["direction_validation_errors"] = list(dir_errors) + preview_direction_consistent(doc)

    from .hlm_live_order_prepare_v1 import rebuild_order_preparation
    from .hlm_live_preview_sync_v1 import rebuild_body_from_exchange_ref
    from .hlm_live_readiness_v1 import refresh_preview_exchange_state

    refresh_preview_exchange_state(doc)
    rb = dict(body or {})
    rb.update(rebuild_body_from_exchange_ref(doc))
    rebuild_order_preparation(doc, body=rb)
    from .hlm_live_preview_sync_v1 import apply_sync_state, assess_preview_sync

    apply_sync_state(doc, assess_preview_sync(session, doc, symbol=sym))
    from .hlm_live_readiness_v1 import compute_preview_blockers

    blk = compute_preview_blockers(doc)
    doc["safety_blockers"] = blk["safety_blockers"]
    doc["exchange_blockers"] = blk["exchange_blockers"]
    doc["policy_blockers"] = blk["policy_blockers"]
    doc["real_arm_blockers"] = blk["real_arm_blockers"]
    doc["readiness_notes"] = blk["notes"]
    path = save_preview(doc, root=preview_root)
    out = {
        "ok": True,
        "idempotent": False,
        "preview": doc,
        "preview_path": str(path),
    }
    from .hlm_live_service_v1 import validate_preview_doc

    out["validation"] = validate_preview_doc(doc)
    return out