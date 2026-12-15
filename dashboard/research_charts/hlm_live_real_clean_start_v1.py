"""Automatic clean execution state before each new REAL trade (not RESET SETUP)."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS, assess_flat_release_eligibility
from .hlm_live_pending_entry_v1 import pending_entry_session_active


def _utc_file_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _archive_root() -> Path:
    root = Path(__file__).resolve().parent / "user_data" / "hlm_real_trade_archive_v1"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _exchange_snapshot_dict(
    *,
    symbol: str,
    long_qty: Decimal,
    short_qty: Decimal,
    open_orders: list[dict[str, Any]] | None,
    setup_id: str,
    session: dict[str, Any],
    positions_ok: bool = True,
    open_orders_ok: bool = True,
) -> dict[str, Any]:
    from .hlm_live_entry_dedup_v1 import matching_setup_open_orders

    orders = list(open_orders or [])
    entry_row = dict((session.get("order_map") or {}).get(LIVE_ENTRY_REF) or {})
    matched = matching_setup_open_orders(orders, setup_id=setup_id, entry_row=entry_row)
    return {
        "ok": True,
        "symbol": symbol.upper(),
        "long_qty": float(long_qty),
        "short_qty": float(short_qty),
        "open_orders_total": len(orders),
        "entry_open_matches": len(matched),
        "setup_open_orders": len([o for o in orders if str(o.get("orderLinkId") or "").startswith("h:")]),
        "positions_ok": bool(positions_ok),
        "open_orders_ok": bool(open_orders_ok),
        "order_writes_disabled": True,
        "source": "real_start_preflight",
    }


def _pending_intent_unresolved(session: dict[str, Any]) -> bool:
    pi = session.get("pending_intent")
    if not isinstance(pi, dict):
        return False
    return str(pi.get("status") or "").lower() == "pending"


def _prior_trade_lifecycle_unresolved(session: dict[str, Any]) -> str | None:
    if session.get("real_session_active"):
        return "real_session_active"
    if pending_entry_session_active(session):
        return "pending_entry_session_active"
    if session.get("entry_submit_inflight") or session.get("entry_amend_inflight"):
        return "entry_coordination_inflight"
    if _pending_intent_unresolved(session):
        return "pending_coordinator_intent_unresolved"
    status = str(session.get("entry_submit_status") or "")
    from .hlm_historical_session_retirement_v1 import HISTORICAL_INCOMPLETE_ACCOUNTING_STATUS

    flat_reconciled = status in (FLAT_RECONCILE_STATUS, HISTORICAL_INCOMPLETE_ACCOUNTING_STATUS)
    if status == "UNKNOWN_RECONCILIATION_REQUIRED":
        return "entry_unknown_reconciliation_required"
    if session.get("entry_terminal_reconcile_required"):
        return "entry_terminal_reconcile_required"
    omap = session.get("order_map") or {}
    if status == "ORDER_CONFIRMED" and (omap.get(LIVE_ENTRY_REF) or session.get("confirmed_position_snapshot")):
        return "prior_trade_session_not_flat_reconciled"
    if flat_reconciled:
        return None
    lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
    hs = str(lc.get("hedge_state") or "")
    if hs in ("HEDGE_SUBMITTING", "HEDGE_PENDING_TRIGGER", "HEDGE_PARTIALLY_FILLED"):
        return "hedge_lifecycle_inflight"
    if hs == "HEDGE_REJECTED" and (omap or lc.get("hedge_order_id")):
        return "hedge_rejected_await_operator_or_reconcile"
    return None


def assess_automatic_clean_start_before_real_trade(
    session: dict[str, Any] | None,
    *,
    symbol: str,
    live_setup_id: str,
    long_qty: Decimal,
    short_qty: Decimal,
    open_orders: list[dict[str, Any]] | None,
    adopt_existing_long: bool = False,
    positions_read_ok: bool = True,
    open_orders_read_ok: bool = True,
    worker_accounting: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Read-only gate: exchange + session must be safe for a new trade."""
    sess = session if isinstance(session, dict) else {}
    if adopt_existing_long:
        if long_qty <= 0:
            return {"ok": False, "blocked": True, "reason": "adopt_no_long_on_exchange"}
        unresolved = _prior_trade_lifecycle_unresolved(sess)
        if unresolved and unresolved != "prior_trade_session_not_flat_reconciled":
            return {"ok": False, "blocked": True, "reason": unresolved, "stage": "clean_start_gate"}
        return {"ok": True, "blocked": False, "skipped": "adopt_path"}

    snap = _exchange_snapshot_dict(
        symbol=symbol,
        long_qty=long_qty,
        short_qty=short_qty,
        open_orders=open_orders,
        setup_id=live_setup_id,
        session=sess,
        positions_ok=positions_read_ok,
        open_orders_ok=open_orders_read_ok,
    )
    from .hlm_live_flat_position_reconcile_v1 import reconcile_position_authority_for_clean_start_gate

    pa = reconcile_position_authority_for_clean_start_gate(
        sess,
        symbol=symbol,
        live_setup_id=live_setup_id,
        long_qty=long_qty,
        short_qty=short_qty,
        worker_accounting=worker_accounting,
        positions_read_ok=positions_read_ok,
    )
    flat = assess_flat_release_eligibility(
        session=sess,
        exchange_snapshot=snap,
        position_authority=pa,
        worker_accounting=worker_accounting,
    )
    if not flat.get("ok"):
        return {
            "ok": False,
            "blocked": True,
            "reason": flat.get("reason") or "exchange_not_ready_for_new_trade",
            "stage": "clean_start_gate",
            "exchange_snapshot": snap,
        }
    unresolved = _prior_trade_lifecycle_unresolved(sess)
    if unresolved:
        return {
            "ok": False,
            "blocked": True,
            "reason": unresolved,
            "stage": "clean_start_gate",
            "exchange_snapshot": snap,
        }
    return {"ok": True, "blocked": False, "exchange_snapshot": snap}


def archive_trade_execution_state(
    session: dict[str, Any],
    *,
    symbol: str,
    live_setup_id: str,
    preview: dict[str, Any] | None = None,
) -> Path:
    """Persist historical execution slice (analysis only — not active state)."""
    sym = symbol.upper()
    tg = int(session.get("trade_generation") or 0)
    stamp = _utc_file_stamp()
    fname = f"{sym}_{live_setup_id.replace('/', '_')}_tg{tg}_{stamp}.json"
    path = _archive_root() / fname
    payload = {
        "archived_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "symbol": sym,
        "live_setup_id": live_setup_id,
        "trade_generation": tg,
        "session": session,
        "preview_excerpt": {
            "revision": (preview or {}).get("revision"),
            "trade_generation": (preview or {}).get("trade_generation"),
            "strategy": dict((preview or {}).get("strategy") or {}),
            "action_line_count": len((preview or {}).get("action_lines") or []),
        },
    }
    path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    try:
        from .hlm_live_real_audit_v1 import append_audit_event

        append_audit_event(
            symbol=sym,
            live_setup_id=live_setup_id,
            event_type="real_trade_execution_archived",
            payload={"archive_path": str(path), "trade_generation": tg},
        )
    except Exception:
        pass
    return path


def _empty_hedge_lifecycle() -> dict[str, Any]:
    return {
        "schema": "p1hfg_v1",
        "hedge_state": None,
        "tp_state": None,
        "hedge_cum_filled_qty": "0",
        "tp_submitted_qty": None,
        "first_tp_done": False,
        "close_rest_state": None,
        "close_rest_done": False,
        "rehedge_state": None,
        "rehedge_qty_amend_state": None,
        "rehedge_cycle_gen": 0,
        "blockers": [],
        "timing": {},
    }


def clear_active_trade_execution_state(session: dict[str, Any]) -> list[str]:
    """Strip trade-specific active bindings; preserve archives and monotonic generations."""
    cleared: list[str] = []
    for key in (
        "order_map",
        "logical_order_identities",
        "confirmed_position_snapshot",
        "position_authority",
        "exit_legs",
        "hedge_submit_pending_identity",
        "hlm_state_snapshot_meta",
        "hlm_legacy_main_state_hint",
        "accounting",
        "worker_position_hint",
        "worker_last_tick",
        "combined_be",
        "applied_exit_revision",
        "manual_exit_overrides",
        "manual_exit_override_meta",
        "initial_long_tp_sync_meta",
        "exchange_error",
        "entry_coordination",
        "exchange_lifecycle_confirmations",
        "execution_accounting_pending",
        "execution_accounting_recovery_recommended",
        "accounting_position_discrepancy",
        "order_authority",
        "partial_tp_fill_history",
        "close_rest_deferred_at_ms",
    ):
        if key in session:
            session.pop(key, None)
            cleared.append(key)
    if session.get("pending_intent"):
        pi = dict(session["pending_intent"])
        if str(pi.get("status") or "") != "pending":
            session.pop("pending_intent", None)
            cleared.append("pending_intent")
    session["order_map"] = {}
    session["exit_legs"] = {}
    session["dynamic_exits_armed"] = False
    session["setup_completed"] = False
    session["hedge_lifecycle_p1hfg"] = _empty_hedge_lifecycle()
    session.pop("hedge_close_25_fill_confirmed", None)
    session.pop("hedge_close_25_fill_confirmed_generation", None)
    session.pop("real_session_active", None)
    session["real_session_active"] = False
    session["pending_entry_session_active"] = False
    if str(session.get("entry_submit_status") or "") != FLAT_RECONCILE_STATUS:
        session["entry_submit_status"] = FLAT_RECONCILE_STATUS
        session["entry_terminal_outcome"] = session.get("entry_terminal_outcome") or "position_flat_externally"
    return cleared


def refresh_preview_planned_state_from_chart(
    chart_session: Any | None,
    preview: dict[str, Any],
    *,
    symbol: str,
    session_doc: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Preserve drawings; rebuild planned lines and operator fields from authoritative chart."""
    from .hlm_hedge_schema_v1 import EXECUTION_STATUS_DRAFT
    from .hlm_live_preview_sync_v1 import rebind_preview_action_lines_from_chart
    from .hlm_live_real_start_state_v1 import (
        complete_pre_start_trade_lifecycle,
        normalize_pre_start_preview_before_rebind,
    )

    sym = symbol.upper()
    if chart_session is not None:
        normalize_pre_start_preview_before_rebind(chart_session, preview, symbol=sym)
        rebind_preview_action_lines_from_chart(chart_session, preview, symbol=sym)
    strat = dict(preview.get("strategy") or {})
    for stale_key in (
        "confirmed_entry_fill_price",
        "limit_price_source",
    ):
        strat.pop(stale_key, None)
    if strat.get("exit_phase") != "initial":
        strat["exit_phase"] = "initial"
    preview["strategy"] = strat
    for line in preview.get("action_lines") or []:
        if not isinstance(line, dict):
            continue
        line.pop("exchange_order_id", None)
        line.pop("exchange_trigger_price", None)
        line.pop("exchange_limit_price", None)
        line.pop("hedge_fill_demoted", None)
        line["exchange_status"] = EXECUTION_STATUS_DRAFT
    preview["real_session_active"] = False
    preview["pending_entry_session_active"] = False
    preview.pop("pre_start_validation_hints", None)
    complete_pre_start_trade_lifecycle(
        preview,
        session_doc,
        symbol=sym,
        session=chart_session,
    )
    return {"ok": True, "revision": preview.get("revision"), "trade_generation": preview.get("trade_generation")}


def _align_trade_generation(session: dict[str, Any], preview: dict[str, Any]) -> None:
    sess_tg = int(session.get("trade_generation") or 0)
    prev_tg = int(preview.get("trade_generation") or 0)
    aligned = max(sess_tg, prev_tg)
    session["trade_generation"] = aligned
    preview["trade_generation"] = aligned


def session_has_stale_active_execution_bindings(session: dict[str, Any]) -> bool:
    if session.get("order_map") or session.get("logical_order_identities") or session.get("confirmed_position_snapshot"):
        return True
    if session.get("exit_legs") or session.get("position_authority") or session.get("manual_exit_overrides"):
        return True
    lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
    if lc.get("hedge_state") or lc.get("hedge_order_id"):
        return True
    if session.get("dynamic_exits_armed") or session.get("setup_completed"):
        return True
    return False


def prepare_automatic_clean_start_for_real_trade(
    session: dict[str, Any],
    preview: dict[str, Any],
    *,
    symbol: str,
    live_setup_id: str,
    long_qty: Decimal,
    short_qty: Decimal,
    open_orders: list[dict[str, Any]] | None,
    adopt_existing_long: bool = False,
    chart_session: Any | None = None,
    executor: Any | None = None,
) -> dict[str, Any]:
    """Archive prior trade slice, wipe active bindings, preserve chart-planned setup."""
    gate = assess_automatic_clean_start_before_real_trade(
        session,
        symbol=symbol,
        live_setup_id=live_setup_id,
        long_qty=long_qty,
        short_qty=short_qty,
        open_orders=open_orders,
        adopt_existing_long=adopt_existing_long,
    )
    if gate.get("blocked") or not gate.get("ok"):
        return {**gate, "stage": gate.get("stage") or "clean_start_gate"}
    if gate.get("skipped"):
        return {**gate, "applied": False}

    sess = dict(session)
    sess.setdefault("symbol", str(symbol).upper())
    sess.setdefault("live_setup_id", str(live_setup_id))
    archive_path: str | None = None
    tg = int(sess.get("trade_generation") or 0)
    should_archive = tg >= 1 or session_has_stale_active_execution_bindings(sess)
    if should_archive:
        try:
            archive_path = str(
                archive_trade_execution_state(sess, symbol=symbol, live_setup_id=live_setup_id, preview=preview)
            )
        except Exception as exc:
            return {
                "ok": False,
                "blocked": True,
                "reason": "trade_archive_failed",
                "detail": str(exc),
                "stage": "clean_start_archive",
            }

    cleared = clear_active_trade_execution_state(sess)
    preview_meta = refresh_preview_planned_state_from_chart(
        chart_session,
        preview,
        symbol=symbol,
        session_doc=sess,
    )
    try:
        from .hlm_exit_phase_v1 import reset_exit_state_for_automatic_clean_start

        base_setup = live_setup_id.replace("-live", "")
        reset_exit_state_for_automatic_clean_start(
            hedge_setup_id=base_setup,
            symbol=symbol,
            strategy=dict(preview.get("strategy") or {}),
        )
    except Exception:
        pass
    preview.pop("dynamic_exits_armed", None)
    _align_trade_generation(sess, preview)
    if not adopt_existing_long and executor is not None:
        from .hlm_worker_engine_v1 import synchronize_worker_trade_generation_for_new_entry

        worker_sync = synchronize_worker_trade_generation_for_new_entry(
            sess,
            symbol=symbol,
            live_setup_id=live_setup_id,
            executor=executor,
        )
        if worker_sync.get("blocked") or not worker_sync.get("ok", True):
            return {
                **worker_sync,
                "stage": "clean_start_worker_sync",
                "applied": False,
            }
        if worker_sync.get("trade_generation"):
            sess["trade_generation"] = int(worker_sync["trade_generation"])
            preview["trade_generation"] = int(worker_sync["trade_generation"])
    return {
        "ok": True,
        "blocked": False,
        "applied": True,
        "archive_path": archive_path,
        "cleared_fields": cleared,
        "preview_refresh": preview_meta,
        "session": sess,
        "trade_generation": sess.get("trade_generation"),
        "exchange_snapshot": gate.get("exchange_snapshot"),
    }


def _disk_flat_reconciled_for_clean_start(doc: dict[str, Any]) -> bool:
    from .hlm_historical_session_retirement_v1 import HISTORICAL_INCOMPLETE_ACCOUNTING_STATUS
    from .hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS

    status = str(doc.get("entry_submit_status") or "")
    return status in (FLAT_RECONCILE_STATUS, HISTORICAL_INCOMPLETE_ACCOUNTING_STATUS)


def _dec_qty(val: Any) -> Decimal:
    if val is None:
        return Decimal("0")
    try:
        return Decimal(str(val))
    except Exception:
        return Decimal("0")


_ACTIVE_ORDER_STATUSES = frozenset(
    {
        "New",
        "Created",
        "Untriggered",
        "PartiallyFilled",
        "PartiallyFilledCanceled",
        "Active",
    }
)


def _disk_order_map_blocks_clean_start(omap: dict[str, Any]) -> bool:
    """Block only when bindings look live/non-terminal (post-preflight execution), not stale retirement."""
    if not omap:
        return False
    for row in omap.values():
        if not isinstance(row, dict):
            return True
        ex_st = str(row.get("exchange_status") or row.get("status") or "")
        if ex_st in _ACTIVE_ORDER_STATUSES:
            return True
    return False


def _disk_confirmed_snapshot_blocks_clean_start(snap: dict[str, Any], *, disk_tg: int) -> bool:
    """True when snapshot represents unresolved or newly created execution (not retireable history)."""
    status = str(snap.get("status") or "")
    if status in ("pending_rest", "pending", "mismatch_blocked"):
        return True
    if status == "stale":
        if list(snap.get("reconciliation_blockers") or []) or list(snap.get("pending_execution_ids") or []):
            return True
    pending_ids = list(snap.get("pending_execution_ids") or [])
    if pending_ids:
        return True
    if status == "confirmed":
        snap_tg = snap.get("trade_generation")
        snap_gen = disk_tg
        if snap_tg is not None:
            try:
                snap_gen = int(snap_tg)
            except (TypeError, ValueError):
                return True
        if snap_gen > disk_tg:
            return True
        # Confirmed qty on disk at or below session TG is retireable once REST preflight is flat.
        return False
    if status and status not in ("confirmed",):
        return True
    return False


def _disk_position_authority_blocks_clean_start(pa: dict[str, Any], doc: dict[str, Any]) -> bool:
    from .hlm_position_authority_v1 import CONFIRMED_FLAT

    disk_tg = int(doc.get("trade_generation") or 0)
    pa_gen = pa.get("trade_generation")
    pa_tg = disk_tg
    if pa_gen is not None:
        try:
            pa_tg = int(pa_gen)
        except (TypeError, ValueError):
            return True
    if pa_tg < disk_tg:
        return False
    if pa_tg > disk_tg:
        return True
    if list(pa.get("conflicts") or []):
        return True
    if _dec_qty(pa.get("current_long_qty")) > 0 or _dec_qty(pa.get("current_short_qty")) > 0:
        return True
    long_state = str(pa.get("long_state") or "")
    short_state = str(pa.get("short_state") or "")
    if long_state and long_state != CONFIRMED_FLAT:
        return True
    if short_state and short_state != CONFIRMED_FLAT:
        return True
    return False


def _disk_clean_start_concurrency_block_reason(doc: dict[str, Any]) -> str | None:
    """Execution-relevant disk drift after preflight; flat status string alone is never sufficient."""
    omap = doc.get("order_map")
    if isinstance(omap, dict) and _disk_order_map_blocks_clean_start(omap):
        return "concurrent_active_execution_on_disk"

    snap = doc.get("confirmed_position_snapshot")
    if isinstance(snap, dict) and snap:
        if _disk_confirmed_snapshot_blocks_clean_start(snap, disk_tg=int(doc.get("trade_generation") or 0)):
            return "concurrent_pending_reconciliation_snapshot"

    pa = doc.get("position_authority")
    if isinstance(pa, dict) and pa and _disk_position_authority_blocks_clean_start(pa, doc):
        return "concurrent_position_authority_conflict"

    if doc.get("logical_order_identities") or doc.get("execution_accounting_pending"):
        return "concurrent_active_execution_on_disk"

    lc = dict(doc.get("hedge_lifecycle_p1hfg") or {})
    hs = str(lc.get("hedge_state") or "")
    if hs in ("HEDGE_SUBMITTING", "HEDGE_PENDING_TRIGGER", "HEDGE_PARTIALLY_FILLED", "HEDGE_OPEN"):
        return "concurrent_active_execution_on_disk"
    if hs == "HEDGE_REJECTED" and (lc.get("hedge_order_id") or lc.get("hedge_cum_filled_qty")):
        return "concurrent_active_execution_on_disk"

    if not _disk_flat_reconciled_for_clean_start(doc):
        if session_has_stale_active_execution_bindings(doc):
            return "concurrent_active_execution_on_disk"
    return None


def _validate_disk_for_clean_start_persist(
    doc: dict[str, Any],
    *,
    symbol: str,
    live_setup_id: str,
    proposed_trade_generation: int,
) -> None:
    """Fail closed when on-disk state is not safe to apply automatic clean-start bindings."""
    from hlm.persistence.session_revision import RealSessionPersistError

    from .hlm_live_pending_entry_v1 import pending_entry_session_active

    sym = symbol.upper()
    sid = str(live_setup_id or "")
    if str(doc.get("symbol") or "").upper() != sym or str(doc.get("live_setup_id") or "") != sid:
        raise RealSessionPersistError("clean_start_identity_mismatch")
    disk_tg = int(doc.get("trade_generation") or 0)
    if int(proposed_trade_generation) < disk_tg:
        raise RealSessionPersistError("trade_generation_regression_blocked")
    if doc.get("entry_submit_inflight") or doc.get("entry_amend_inflight"):
        raise RealSessionPersistError("entry_coordination_inflight")
    if doc.get("real_session_active") or pending_entry_session_active(doc):
        raise RealSessionPersistError("concurrent_session_activation")
    concurrency = _disk_clean_start_concurrency_block_reason(doc)
    if concurrency:
        raise RealSessionPersistError(concurrency)


def _build_automatic_clean_start_patch(
    cleaned_session: dict[str, Any],
    cleared_fields: list[str] | None,
) -> dict[str, Any]:
    """Whitelist clean-start fields only; unrelated disk fields are preserved."""
    from hlm.persistence.session_patch import SESSION_PATCH_UNSET

    patch: dict[str, Any] = {}
    for key in cleared_fields or []:
        patch[key] = SESSION_PATCH_UNSET
    for key in (
        "trade_generation",
        "entry_submit_status",
        "entry_terminal_outcome",
        "real_session_active",
        "pending_entry_session_active",
        "hedge_lifecycle_p1hfg",
        "dynamic_exits_armed",
        "setup_completed",
        "primary_side",
    ):
        if key in cleaned_session:
            patch[key] = cleaned_session[key]
    if "exit_legs" in cleaned_session:
        patch["exit_legs"] = dict(cleaned_session.get("exit_legs") or {})
    return patch


def persist_automatic_clean_start_session(
    cleaned_session: dict[str, Any],
    *,
    symbol: str | None = None,
    live_setup_id: str | None = None,
    cleared_fields: list[str] | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Merge clean-start patch onto authoritative on-disk doc (revision-safe, no stale overwrite)."""
    from hlm.persistence.session_patch import SESSION_PATCH_UNSET, merge_session_doc_patch

    from .hlm_live_real_store_v1 import mutate_real_session, resolve_real_exec_dir

    sym = str(cleaned_session.get("symbol") or symbol or "").upper()
    live_sid = str(cleaned_session.get("live_setup_id") or live_setup_id or "")
    if not sym or not live_sid:
        raise ValueError("clean_start_session_incomplete")
    proposed_tg = int(cleaned_session.get("trade_generation") or 0)
    cleared = list(cleared_fields or [])
    patch = _build_automatic_clean_start_patch(cleaned_session, cleared)
    root = root or resolve_real_exec_dir()

    def mutator(doc: dict[str, Any]) -> None:
        _validate_disk_for_clean_start_persist(
            doc,
            symbol=sym,
            live_setup_id=live_sid,
            proposed_trade_generation=proposed_tg,
        )
        merge_session_doc_patch(doc, patch)
        disk_tg = int(doc.get("trade_generation") or 0)
        patch_tg = int(cleaned_session.get("trade_generation") or disk_tg or 0)
        doc["trade_generation"] = max(disk_tg, patch_tg, proposed_tg)
        if "order_map" in cleared:
            doc["order_map"] = {}

    return mutate_real_session(sym, live_sid, mutator, root=root)