"""SAFE RESET SETUP — flat-gated prepared-state cleanup (no exchange writes)."""

from __future__ import annotations

import json
import os
import shutil
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from .hlm_hedge_schema_v1 import HlmHedgeValidationError, is_hedge_hline_metadata
from .hlm_live_gate_v1 import assert_live_execution_locked
from .hlm_live_store_v1 import delete_preview, load_preview, resolve_live_preview_dir
from .hlm_setup_registry_v1 import setup_id_for_symbol


def _utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H%M%SZ")


def _archive_dir() -> Path:
    base = Path(__file__).resolve().parent / "user_data" / "hlm_safe_reset_archive_v1"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _live_exchange_gate_reads_allowed() -> bool:
    """Pytest isolation must not read production exchange for flat gate (fail closed)."""
    if os.environ.get("HLM_TEST_ISOLATION_ACTIVE", "").strip() != "1":
        return True
    return os.environ.get("HLM_TEST_ALLOW_REAL_BYBIT_NETWORK", "").strip() == "1"


def _live_execution_locked_for_reset() -> bool:
    """Non-raising mirror of assert_live_execution_locked for gate profiling."""
    try:
        assert_live_execution_locked()
        return True
    except Exception:
        return False


def _worker_status_path() -> Path:
    return Path(__file__).resolve().parent / "user_data" / "hlm_worker" / "status.json"


def _load_worker_status_snapshot() -> tuple[dict[str, Any], list[str]]:
    worker: dict[str, Any] = {}
    blockers: list[str] = []
    worker_path = _worker_status_path()
    if worker_path.is_file():
        try:
            worker = json.loads(worker_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            blockers.append("worker:status_unreadable")
    else:
        blockers.append("worker:status_missing")
    return worker, blockers


def _append_drawing_exchange_binding_blockers(
    *,
    workspace_session: Any,
    symbol: str,
    flat_gate_for_binding: dict[str, Any],
) -> list[str]:
    from .hlm_hedge_schema_v1 import is_hedge_hline_metadata
    from .hlm_hedge_service_v1 import has_unresolved_exchange_hedge_binding

    sym = symbol.upper()
    out: list[str] = []
    for drawing in list(workspace_session.drawings.get_drawings(sym, include_hidden=True)):
        if drawing.drawing_type != "hline":
            continue
        meta = dict(drawing.metadata or {})
        if not is_hedge_hline_metadata(meta):
            continue
        if has_unresolved_exchange_hedge_binding(meta, flat_gate=flat_gate_for_binding):
            out.append("drawing:unresolved_exchange_binding")
            break
    return out


_ENTRY_FLAT_RECONCILED = "ENTRY_POSITION_FLAT_RECONCILED"
_HISTORICAL_LATCH_DIAGNOSTIC = (
    "historical_opening_writes_latch_non_blocking:"
    "s0_idle_entry_flat_reconciled_position_authority_confirmed_flat_rest_proven"
)


def _session_order_map_empty(doc: dict[str, Any]) -> bool:
    omap = doc.get("order_map")
    if omap is None:
        return True
    if not isinstance(omap, dict):
        return False
    return not omap


def historical_opening_writes_latch_non_blocking_for_prepared_local(
    doc: dict[str, Any] | None,
    *,
    exchange_flat_proven: bool,
    real_active: bool,
    pending: bool,
    accounting_recovery_pending: bool,
) -> bool:
    """True when a persisted opening_writes_blocked latch is historical idle protection only."""
    if not doc or not doc.get("opening_writes_blocked"):
        return False
    if not exchange_flat_proven or real_active or pending or accounting_recovery_pending:
        return False
    if doc.get("hlm_exit_reconciliation_active"):
        return False
    if doc.get("accounting_recovery_pending"):
        return False
    from .hlm_central_state_snapshot_v1 import S0_IDLE

    if str(doc.get("hlm_main_state") or "").strip() != S0_IDLE:
        return False
    if str(doc.get("entry_submit_status") or "").strip() != _ENTRY_FLAT_RECONCILED:
        return False
    if not _session_order_map_empty(doc):
        return False
    from .hlm_central_state_snapshot_v1 import classify_flat_evidence

    flat = classify_flat_evidence(doc)
    if not flat.get("position_authority_present"):
        return False
    if flat.get("authority_blocks_flat"):
        return False
    if not flat.get("all_positions_confirmed_flat"):
        return False
    return True


def assess_safe_reset_flat_gate(*, symbol: str, workspace_session: Any | None = None) -> dict[str, Any]:
    """Fresh exchange + session gate; fails closed on missing or stale private read."""
    from .hlm_bybit_readonly_v1 import HlmPrivateReadBlocked, fetch_open_orders, fetch_positions, private_read_status
    from .hlm_live_pending_entry_v1 import pending_entry_session_active
    from .hlm_live_real_session_v1 import real_session_active
    from .hlm_live_real_store_v1 import load_real_session

    sym = symbol.upper()
    sid = f"{setup_id_for_symbol(sym) or f'hlm-{sym.lower()}'}-live"
    blockers: list[str] = []

    exchange_reads_allowed = _live_exchange_gate_reads_allowed()

    try:
        private_read_status()
    except HlmPrivateReadBlocked as exc:
        blockers.append(f"private_read:{exc}")

    long_s = short_s = None
    order_count: int | None = None
    positions_ok = False
    orders_ok = False
    if not exchange_reads_allowed:
        blockers.append("test:isolated_exchange_gate_forbidden")
    try:
        if not exchange_reads_allowed:
            raise HlmPrivateReadBlocked("isolated test env")
        pos = fetch_positions(sym)
        if isinstance(pos, dict) and pos.get("ok"):
            positions_ok = True
            long_s, short_s = "0", "0"
            for row in pos.get("long") or []:
                long_s = str(row.get("size") or row.get("qty") or "0")
            for row in pos.get("short") or []:
                short_s = str(row.get("size") or row.get("qty") or "0")
        else:
            blockers.append("exchange:positions_unavailable")
    except HlmPrivateReadBlocked:
        blockers.append("exchange:positions_blocked")
    except Exception:
        blockers.append("exchange:positions_error")

    try:
        if not exchange_reads_allowed:
            raise HlmPrivateReadBlocked("isolated test env")
        orders = fetch_open_orders(sym)
        if isinstance(orders, dict) and orders.get("ok"):
            orders_ok = True
            order_count = len(orders.get("orders") or [])
        else:
            blockers.append("exchange:open_orders_unavailable")
    except HlmPrivateReadBlocked:
        blockers.append("exchange:open_orders_blocked")
    except Exception:
        blockers.append("exchange:open_orders_error")

    if positions_ok:
        try:
            if Decimal(str(long_s or "0")) != 0:
                blockers.append("exchange:long_not_flat")
            if Decimal(str(short_s or "0")) != 0:
                blockers.append("exchange:short_not_flat")
        except Exception:
            blockers.append("exchange:position_parse_error")

    if orders_ok and int(order_count or 0) != 0:
        blockers.append("exchange:open_orders_present")

    doc = load_real_session(sym, sid)
    real_active = bool(doc and doc.get("real_session_active"))
    pending = pending_entry_session_active(doc) if doc else False
    if real_active:
        blockers.append("session:real_session_active")
    if pending:
        blockers.append("session:pending_entry_active")
    if doc and str(doc.get("flat_reconcile_status") or "").upper() == "UNKNOWN":
        blockers.append("session:unknown_flat_reconcile")

    from .hlm_flat_accounting_recovery_v1 import session_accounting_recovery_pending

    accounting_recovery = bool(doc and session_accounting_recovery_pending(doc))
    if accounting_recovery:
        blockers.append("session:accounting_recovery_pending")

    preview = load_preview(sym, sid, root=resolve_live_preview_dir())
    if preview:
        for row in preview.get("action_lines") or []:
            st = str(row.get("exchange_status") or "").upper()
            if st in ("REPLACING", "ACTIVE", "PENDING", "SUBMITTING"):
                blockers.append("preview:in_flight_action_line")
                break

    binding_gate = {
        "ok": False,
        "real_session_active": real_active,
        "open_orders_count": int(order_count or 0),
    }
    exchange_flat_proven = (
        positions_ok
        and orders_ok
        and int(order_count or 0) == 0
        and not real_active
        and not pending
        and "exchange:long_not_flat" not in blockers
        and "exchange:short_not_flat" not in blockers
    )
    if exchange_flat_proven:
        binding_gate["ok"] = True

    historical_opening_writes_latch_non_blocking = False
    if doc and doc.get("opening_writes_blocked"):
        historical_opening_writes_latch_non_blocking = (
            historical_opening_writes_latch_non_blocking_for_prepared_local(
                doc,
                exchange_flat_proven=exchange_flat_proven,
                real_active=real_active,
                pending=pending,
                accounting_recovery_pending=accounting_recovery,
            )
        )
        if not historical_opening_writes_latch_non_blocking:
            blockers.append("session:opening_writes_blocked")

    if workspace_session is not None:
        blockers.extend(
            _append_drawing_exchange_binding_blockers(
                workspace_session=workspace_session,
                symbol=sym,
                flat_gate_for_binding=binding_gate,
            )
        )

    worker, worker_blockers = _load_worker_status_snapshot()
    blockers.extend(worker_blockers)
    ws = worker.get("ws") or {}
    ws_ready = bool(ws.get("connected") and ws.get("authenticated"))
    if not worker.get("worker_online"):
        blockers.append("worker:offline")
    if worker.get("last_execution_fault"):
        blockers.append("worker:execution_fault")

    from .hlm_live_p6_real_gate_v1 import real_execution_armed
    from .hlm_worker_guard_v1 import order_execution_disabled_flag

    pre_ws_blockers = list(blockers)
    prepared_local_eligible = (
        not pre_ws_blockers
        and exchange_flat_proven
        and not (doc and str(doc.get("flat_reconcile_status") or "").upper() == "UNKNOWN")
        and not worker.get("last_execution_fault")
        and bool(worker.get("worker_online"))
        and not real_execution_armed()
        and order_execution_disabled_flag()
        and _live_execution_locked_for_reset()
    )
    if not ws_ready and not prepared_local_eligible:
        blockers.append("worker:ws_not_ready")

    gate_profile = (
        "prepared_local"
        if prepared_local_eligible and not ws_ready
        else "exchange_lifecycle"
    )

    ok = not blockers
    return {
        "ok": ok,
        "symbol": sym,
        "live_setup_id": sid,
        "long_size": long_s,
        "short_size": short_s,
        "open_orders_count": order_count,
        "real_session_active": real_active,
        "pending_entry_session_active": pending,
        "blockers": blockers,
        "gate_profile": gate_profile,
        "ws_ready": ws_ready,
        "prepared_local_eligible": prepared_local_eligible,
        "historical_opening_writes_latch_non_blocking": historical_opening_writes_latch_non_blocking,
        "historical_opening_writes_latch_diagnostic": (
            _HISTORICAL_LATCH_DIAGNOSTIC if historical_opening_writes_latch_non_blocking else None
        ),
        "actual_exchange_writes": 0,
    }


def _extract_preserved_preferences(preview: dict[str, Any] | None, body: dict[str, Any]) -> dict[str, str]:
    strat = dict((preview or {}).get("strategy") or {})
    out: dict[str, str] = {}
    for key, src in (
        ("planned_long_qty", body.get("planned_long_qty") or strat.get("planned_long_qty")),
        ("entry_type", body.get("entry_type") or strat.get("entry_type") or "Market"),
        ("close_rest_offset_pct", body.get("close_rest_offset_pct") or strat.get("close_rest_offset_pct")),
        (
            "close_rest_offset_pct_semantics",
            body.get("close_rest_offset_pct_semantics") or strat.get("close_rest_offset_pct_semantics"),
        ),
    ):
        if src not in (None, ""):
            out[key] = str(src).strip()
    return out


def _backup_symbol_state(*, symbol: str, stamp: str) -> Path:
    sym = symbol.upper()
    dest = _archive_dir() / f"{sym}_{stamp}"
    dest.mkdir(parents=True, exist_ok=True)
    ud = Path(__file__).resolve().parent / "user_data"
    sim_root = Path(os.environ.get("HLM_SIM_USER_DATA_DIR", str(ud / "hlm_sim_prod_v1")))
    paths = [
        ud / "drawings.json",
        resolve_live_preview_dir(),
        sim_root / "sim_lab",
    ]
    for src in paths:
        if not src.exists():
            continue
        name = src.name
        if src.is_dir():
            shutil.copytree(src, dest / name, dirs_exist_ok=True)
        else:
            shutil.copy2(src, dest / name)
    setup = setup_id_for_symbol(sym) or f"hlm-{sym.lower()}"
    live_sid = f"{setup}-live"
    prev_file = resolve_live_preview_dir() / f"{sym}_{live_sid.replace('/', '_')}_preview.json"
    if prev_file.is_file():
        shutil.copy2(prev_file, dest / prev_file.name)
    manifest = {"symbol": sym, "archived_at": stamp, "paths": [str(dest)]}
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return dest


def _archive_drawing_records(session: Any, *, symbol: str, drawing_ids: list[str], stamp: str) -> Path:
    sym = symbol.upper()
    rows: list[dict[str, Any]] = []
    for did in drawing_ids:
        try:
            d = session.drawings.get_drawing(did)
        except KeyError:
            continue
        if d is None:
            continue
        rows.append(
            {
                "drawing_id": d.drawing_id,
                "symbol": d.symbol,
                "price": d.price,
                "metadata": dict(d.metadata or {}),
                "style": {
                    "color": getattr(d.style, "color", None),
                    "width": float(getattr(d.style, "width", 0) or 0),
                    "line_style": getattr(d.style, "line_style", None),
                },
            }
        )
    out = _archive_dir() / f"{sym}_{stamp}_hedge_hlines.json"
    out.write_text(json.dumps({"archived_at": stamp, "symbol": sym, "drawings": rows}, indent=2), encoding="utf-8")
    return out


def safe_reset_setup(session: Any, body: dict[str, Any]) -> dict[str, Any]:
    """
    Reset prepared HLM state for one symbol: archive+remove SIM hedge hlines, discard preview,
    idle SIM lab, preserve operator qty/entry/offset (not trigger prices).
    """
    assert_live_execution_locked()
    raw_confirm = body.get("confirm") if body.get("confirm") is not None else body.get("confirmed")
    if isinstance(raw_confirm, bool):
        confirmed = raw_confirm
    else:
        confirmed = str(raw_confirm or "").lower() in ("1", "true", "yes")
    if not confirmed:
        raise HlmHedgeValidationError("safe reset requires confirm=true")

    sym = str(body.get("symbol") or "").upper()
    if not sym:
        raise HlmHedgeValidationError("symbol required")

    from .hlm_live_gate_v1 import require_live_preview_enabled

    require_live_preview_enabled()

    from .hlm_live_service_v1 import resolve_live_setup_id

    setup = setup_id_for_symbol(sym) or f"hlm-{sym.lower()}"
    sid = resolve_live_setup_id(body, sym)

    from .hlm_live_worker_queue_v1 import serialized_setup

    t0 = time.monotonic()
    with serialized_setup(sym, sid, blocking=True) as lock_acquired:
        if not lock_acquired:
            raise HlmHedgeValidationError("safe reset blocked: setup:serialization_busy")
        gate = assess_safe_reset_flat_gate(symbol=sym, workspace_session=session)
        t_gate = time.monotonic()
        if not gate.get("ok"):
            raise HlmHedgeValidationError("safe reset blocked: " + ",".join(gate.get("blockers") or ["unknown"]))

        preview = load_preview(sym, sid, root=resolve_live_preview_dir())
        preview_revision_before = int((preview or {}).get("revision") or 0)
        preserved = _extract_preserved_preferences(preview, body)
        stamp = _utc_stamp()
        correlation_id = str(body.get("correlation_id") or f"hlm-safe-reset-{uuid.uuid4().hex[:12]}")
        from .hlm_live_setup_reset_state_v1 import record_setup_reset_state

        record_setup_reset_state(
            sym,
            sid,
            setup_reset_epoch=stamp,
            preserved_preferences=preserved,
            reset_complete=False,
        )

        backup_dir = _backup_symbol_state(symbol=sym, stamp=stamp)
        t_backup = time.monotonic()

        from .hlm_hedge_service_v1 import (
            purge_safe_reset_setup_hlines_for_reset,
            should_purge_safe_reset_setup_hline,
        )

        discarded_preview_id = str((preview or {}).get("preview_id") or "").strip() or None

        # Collect setup-owned HLM hedge hlines (SIM + LIVE preview, incl. initial_long_tp).
        to_purge: list[str] = []
        for drawing in list(session.drawings.get_drawings(sym, include_hidden=True)):
            if drawing.drawing_type != "hline":
                continue
            meta = dict(drawing.metadata or {})
            if not is_hedge_hline_metadata(meta):
                continue
            if should_purge_safe_reset_setup_hline(
                meta, hedge_setup_id=setup, symbol=sym, live_setup_id=sid, flat_gate=gate
            ):
                to_purge.append(drawing.drawing_id)

        archive_path = _archive_drawing_records(session, symbol=sym, drawing_ids=to_purge, stamp=stamp)
        purged = purge_safe_reset_setup_hlines_for_reset(
            session, symbol=sym, hedge_setup_id=setup, live_setup_id=sid, flat_gate=gate
        )
        t_purge = time.monotonic()

        preview_deleted = delete_preview(sym, sid, root=resolve_live_preview_dir())

        from .hlm_manual_sim_lab_v1 import ensure_bundle, reset_bundle

        reset_bundle(symbol=sym, hedge_setup_id=setup, mark_idle=False)
        # Drop stale lab JSON for other setup ids on symbol (same as sim_reset orphan cleanup) without purge_sim_lab extreme?
        from .hlm_manual_sim_lab_v1 import purge_sim_lab_artifacts_for_symbol

        removed_lab = purge_sim_lab_artifacts_for_symbol(sym)
        reset_bundle(symbol=sym, hedge_setup_id=setup, mark_idle=True)
        ensure_bundle(symbol=sym, hedge_setup_id=setup)

        from .hlm_exit_phase_v1 import clear_initial_long_tp_exit_state

        clear_initial_long_tp_exit_state(hedge_setup_id=setup, symbol=sym)

        prefs_path = _archive_dir() / f"{sym}_{stamp}_preserved_preferences.json"
        prefs_path.write_text(json.dumps(preserved, indent=2), encoding="utf-8")

        from .hlm_hedge_service_v1 import hlm_status
        from .hlm_manual_sim_service_v1 import sim_status_payload

        snap = session.snapshot()
        snap["hlm"] = hlm_status(session, symbol=sym)
        try:
            snap["sim_lab"] = sim_status_payload(sym)
        except Exception:
            pass
        t_done = time.monotonic()
        setup_reset_epoch = stamp
        try:
            record_setup_reset_state(
                sym,
                sid,
                setup_reset_epoch=setup_reset_epoch,
                preserved_preferences=preserved,
                reset_complete=True,
            )
        except OSError as exc:
            raise HlmHedgeValidationError("setup_reset_state_persist_failed") from exc
        remaining_hlm = len(
            [
                d
                for d in (session.drawings.get_drawings(sym, include_hidden=True) or [])
                if d.drawing_type == "hline" and is_hedge_hline_metadata(dict(d.metadata or {}))
            ]
        )
        phase_timings_ms = {
            "flat_gate_ms": round((t_gate - t0) * 1000.0, 2),
            "backup_ms": round((t_backup - t_gate) * 1000.0, 2),
            "drawing_purge_ms": round((t_purge - t_backup) * 1000.0, 2),
            "total_ms": round((t_done - t0) * 1000.0, 2),
        }
        try:
            from .hlm_execution_trace_v1 import trace_emit

            trace_emit(
                stage="reset_setup",
                event_type="safe_reset_setup_completed",
                symbol=sym,
                live_setup_id=sid,
                correlation_id=correlation_id,
                payload={
                    "correlation_id": correlation_id,
                    "flat_gate_ok": True,
                    "gate_profile": gate.get("gate_profile"),
                    "preview_revision_before": preview_revision_before,
                    "setup_reset_epoch": setup_reset_epoch,
                    "removed_drawing_ids": purged.get("removed_drawing_ids"),
                    "purge_decisions": purged.get("purge_decisions"),
                    "remaining_hlm_owned_hlines": remaining_hlm,
                    "phase_timings_ms": phase_timings_ms,
                    "chart_reload_recommended": False,
                },
            )
        except Exception:
            pass

        return {
            "ok": True,
            "symbol": sym,
            "hedge_setup_id": setup,
            "live_setup_id": sid,
            "correlation_id": correlation_id,
            "backup_dir": str(backup_dir),
            "hedge_hline_archive": str(archive_path),
            "preview_discarded": preview_deleted,
            "discarded_preview_id": discarded_preview_id,
            "preview_revision_before": preview_revision_before,
            "setup_reset_epoch": setup_reset_epoch,
            "removed_sim_hedge_lines": purged.get("removed_count"),
            "removed_drawing_ids": purged.get("removed_drawing_ids"),
            "purge_decisions": purged.get("purge_decisions"),
            "remaining_hlm_owned_hlines": remaining_hlm,
            "removed_sim_lab_artifacts": removed_lab,
            "preserved_preferences": preserved,
            "flat_gate": gate,
            "gate_profile": gate.get("gate_profile"),
            "phase_timings_ms": phase_timings_ms,
            "chart_reload_recommended": False,
            "hlm_overlay_resync_required": True,
            "exchange_writes": 0,
            "actual_exchange_writes": 0,
            "snapshot": snap,
        }