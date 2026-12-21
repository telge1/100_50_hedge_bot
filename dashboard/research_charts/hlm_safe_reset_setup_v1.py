"""SAFE RESET SETUP — flat-gated prepared-state cleanup (no exchange writes)."""

from __future__ import annotations

import json
import os
import shutil
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from .hlm_perf_v1 import perf_begin, perf_log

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


def assess_safe_reset_flat_gate(*, symbol: str) -> dict[str, Any]:
    """Fresh exchange + session gate; fails closed on missing or stale private read."""
    from .hlm_bybit_readonly_v1 import HlmPrivateReadBlocked, fetch_open_orders, fetch_positions, private_read_status
    from .hlm_live_pending_entry_v1 import pending_entry_session_active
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

    exchange_confirmed_flat = False
    if positions_ok and orders_ok:
        try:
            exchange_confirmed_flat = (
                Decimal(str(long_s or "0")) == 0
                and Decimal(str(short_s or "0")) == 0
                and int(order_count or 0) == 0
            )
        except Exception:
            exchange_confirmed_flat = False

    doc = load_real_session(sym, sid)
    real_active = bool(doc and doc.get("real_session_active"))
    pending = pending_entry_session_active(doc) if doc else False
    if real_active and not exchange_confirmed_flat:
        blockers.append("session:real_session_active")
    if pending:
        blockers.append("session:pending_entry_active")
    if doc and str(doc.get("flat_reconcile_status") or "").upper() == "UNKNOWN":
        blockers.append("session:unknown_flat_reconcile")

    from .hlm_worker_status_v1 import load_worker_status

    worker: dict[str, Any] = load_worker_status()
    if not worker:
        blockers.append("worker:status_missing")
    ws = worker.get("ws") or {}
    if not exchange_confirmed_flat:
        if not worker.get("worker_online"):
            blockers.append("worker:offline")
        if not ws.get("connected") or not ws.get("authenticated"):
            blockers.append("worker:ws_not_ready")
    setup_fault = ((worker.get("setup_state") or {}).get(sid) or {}).get("execution_fault")
    if setup_fault:
        blockers.append("worker:execution_fault")

    preview = load_preview(sym, sid, root=resolve_live_preview_dir())
    if preview:
        for row in preview.get("action_lines") or []:
            st = str(row.get("exchange_status") or "").upper()
            if st in ("REPLACING", "ACTIVE", "PENDING", "SUBMITTING"):
                blockers.append("preview:in_flight_action_line")
                break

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
        "actual_exchange_writes": 0,
    }


def _exchange_bundles_from_flat_gate(gate: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    from .hlm_live_flat_position_reconcile_v1 import positions_bundle_from_exchange_quantities

    sym = str(gate.get("symbol") or "").upper()
    long_q = Decimal(str(gate.get("long_size") or "0"))
    short_q = Decimal(str(gate.get("short_size") or "0"))
    positions_bundle = positions_bundle_from_exchange_quantities(
        symbol=sym,
        long_qty=long_q,
        short_qty=short_q,
        ok=True,
    )
    open_orders_bundle = {
        "ok": True,
        "orders": [],
        "symbol": sym,
    }
    return positions_bundle, open_orders_bundle


def _canonical_session_retirement_at_exchange_flat(
    *,
    symbol: str,
    live_setup_id: str,
    gate: dict[str, Any],
) -> dict[str, Any] | None:
    """Run flat lifecycle / stale cleanup; never fake ENTRY_POSITION_FLAT_RECONCILED."""
    from .hlm_flat_accounting_recovery_v1 import session_accounting_recovery_pending
    from .hlm_live_flat_position_reconcile_v1 import (
        build_flat_reconcile_snapshot,
        needs_flat_position_lifecycle_reconcile,
        needs_stale_flat_reconciled_snapshot_cleanup,
        reconcile_flat_position_lifecycle_session,
    )
    from .hlm_live_real_clean_start_v1 import complete_stale_flat_reconciled_session_cleanup
    from .hlm_live_real_store_v1 import load_real_session, save_real_session
    from .hlm_live_store_v1 import load_preview, resolve_live_preview_dir, save_preview
    from .hlm_worker_engine_v1 import HlmWorkerEngine

    sym = symbol.upper()
    session_doc = load_real_session(sym, live_setup_id)
    if not session_doc:
        return None
    positions_bundle, open_orders_bundle = _exchange_bundles_from_flat_gate(gate)
    exchange_snapshot = build_flat_reconcile_snapshot(
        symbol=sym,
        live_setup_id=live_setup_id,
        session=session_doc,
        positions_bundle=positions_bundle,
        open_orders_bundle=open_orders_bundle,
    )
    preview = load_preview(sym, live_setup_id, root=resolve_live_preview_dir())
    preview_root = resolve_live_preview_dir()

    if needs_flat_position_lifecycle_reconcile(session_doc):
        engine = HlmWorkerEngine()
        engine._require_full = True
        base = live_setup_id.replace("-live", "")
        worker_state = engine.ensure_setup(sym, base)
        engine._load_fills(worker_state)
        session_tg = int(session_doc.get("trade_generation") or 1)
        if (
            worker_state.recorded_trade_generation is not None
            and int(worker_state.recorded_trade_generation) != session_tg
        ):
            return {
                "ok": False,
                "blocked": True,
                "reason": "worker_session_trade_generation_mismatch",
                "session_trade_generation": session_tg,
                "worker_recorded_trade_generation": int(worker_state.recorded_trade_generation),
            }
        if worker_state.recorded_trade_generation is None:
            worker_state.recorded_trade_generation = session_tg
        out = reconcile_flat_position_lifecycle_session(
            symbol=sym,
            live_setup_id=live_setup_id,
            session=session_doc,
            executor=None,
            preview=preview,
            preview_root=preview_root,
            persist_preview=preview is not None,
            exchange_snapshot=exchange_snapshot,
            positions_bundle=positions_bundle,
            open_orders_bundle=open_orders_bundle,
            worker_state=worker_state,
            operator="hlm_safe_reset_setup",
        )
        if preview is not None:
            save_preview(preview, root=preview_root)
        save_real_session(session_doc)
        return out

    if session_accounting_recovery_pending(session_doc):
        from .hlm_flat_accounting_recovery_v1 import maybe_finalize_flat_accounting_recovery_at_worker_tick

        finalized = maybe_finalize_flat_accounting_recovery_at_worker_tick(
            symbol=sym,
            live_setup_id=live_setup_id,
            executor=None,
            session_doc=session_doc,
        )
        return finalized

    if needs_stale_flat_reconciled_snapshot_cleanup(session_doc, exchange_snapshot=exchange_snapshot):
        cleared = complete_stale_flat_reconciled_session_cleanup(session_doc)
        save_real_session(session_doc)
        if preview is not None:
            save_preview(preview, root=preview_root)
        return {"ok": True, "stale_flat_reconciled_cleanup": True, "cleared_fields": cleared}

    return None


def _extract_preserved_preferences(preview: dict[str, Any] | None, body: dict[str, Any]) -> dict[str, str]:
    strat = dict((preview or {}).get("strategy") or {})
    out: dict[str, str] = {}
    for key, src in (
        ("planned_long_qty", body.get("planned_long_qty") or strat.get("planned_long_qty")),
        ("entry_type", body.get("entry_type") or strat.get("entry_type") or "Market"),
        ("close_rest_offset_pct", body.get("close_rest_offset_pct") or strat.get("close_rest_offset_pct")),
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


def _purge_symbol_preview_files(*, symbol: str, backup_dir: Path) -> list[str]:
    """Remove all LIVE preview JSON files for one symbol (backup first)."""
    sym = symbol.upper()
    preview_dir = resolve_live_preview_dir()
    removed: list[str] = []
    if not preview_dir.is_dir():
        return removed
    for path in sorted(preview_dir.glob(f"{sym}_*_preview.json")):
        if not path.is_file():
            continue
        try:
            shutil.copy2(path, backup_dir / path.name)
        except OSError:
            pass
        try:
            path.unlink()
            removed.append(path.name)
        except OSError:
            continue
    return removed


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
    t_total = time.perf_counter()
    sym = str(body.get("symbol") or "").upper()
    rid_in = str(body.get("request_id") or "").strip()
    request_id = perf_begin(symbol=sym or None, request_id=rid_in or None)
    try:
        return _safe_reset_setup_impl(session, body, sym=sym, request_id=request_id, t_total=t_total)
    finally:
        perf_log("hlm.reset.total", t0=t_total, request_id=request_id, symbol=sym or None)


def _safe_reset_setup_impl(
    session: Any,
    body: dict[str, Any],
    *,
    sym: str,
    request_id: str,
    t_total: float,
) -> dict[str, Any]:
    assert_live_execution_locked()
    raw_confirm = body.get("confirm") if body.get("confirm") is not None else body.get("confirmed")
    if isinstance(raw_confirm, bool):
        confirmed = raw_confirm
    else:
        confirmed = str(raw_confirm or "").lower() in ("1", "true", "yes")
    if not confirmed:
        raise HlmHedgeValidationError("safe reset requires confirm=true")

    if not sym:
        raise HlmHedgeValidationError("symbol required")

    t_gate = time.perf_counter()
    gate = assess_safe_reset_flat_gate(symbol=sym)
    perf_log("hlm.reset.flat_gate", t0=t_gate, request_id=request_id, symbol=sym, gate_ok=bool(gate.get("ok")))
    if not gate.get("ok"):
        raise HlmHedgeValidationError("safe reset blocked: " + ",".join(gate.get("blockers") or ["unknown"]))

    from .hlm_live_gate_v1 import require_live_preview_enabled

    require_live_preview_enabled()

    from .hlm_live_service_v1 import resolve_live_setup_id
    from .hlm_live_real_store_v1 import load_real_session, save_real_session
    from .hlm_worker_execution_fault_v1 import clear_worker_execution_fault

    setup = setup_id_for_symbol(sym) or f"hlm-{sym.lower()}"
    sid = resolve_live_setup_id(body, sym)

    try:
        long_flat = Decimal(str(gate.get("long_size") or "0")) == 0
        short_flat = Decimal(str(gate.get("short_size") or "0")) == 0
        orders_flat = int(gate.get("open_orders_count") or 0) == 0
        exchange_flat = long_flat and short_flat and orders_flat
    except Exception:
        exchange_flat = False
    if exchange_flat:
        retirement_out = _canonical_session_retirement_at_exchange_flat(symbol=sym, live_setup_id=sid, gate=gate)
        if isinstance(retirement_out, dict) and retirement_out.get("blocked"):
            reason = str(retirement_out.get("reason") or "canonical_session_retirement_blocked")
            raise HlmHedgeValidationError(f"safe reset blocked: session:{reason}")
        clear_worker_execution_fault(live_setup_id=sid)
        session_after_retirement = load_real_session(sym, sid)
        from .hlm_flat_accounting_recovery_v1 import session_accounting_recovery_pending

        if session_after_retirement and session_accounting_recovery_pending(session_after_retirement):
            raise HlmHedgeValidationError("safe reset blocked: session:accounting_recovery_pending")
    preview = load_preview(sym, sid, root=resolve_live_preview_dir())
    preserved = _extract_preserved_preferences(preview, body)
    stamp = _utc_stamp()

    t_backup = time.perf_counter()
    backup_dir = _backup_symbol_state(symbol=sym, stamp=stamp)
    perf_log("hlm.reset.archive_backup", t0=t_backup, request_id=request_id, symbol=sym)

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
            meta,
            hedge_setup_id=setup,
            symbol=sym,
            live_setup_id=sid,
            rest_exchange_confirmed_flat=exchange_flat,
        ):
            to_purge.append(drawing.drawing_id)

    t_purge = time.perf_counter()
    archive_path = _archive_drawing_records(session, symbol=sym, drawing_ids=to_purge, stamp=stamp)
    purged = purge_safe_reset_setup_hlines_for_reset(
        session,
        symbol=sym,
        hedge_setup_id=setup,
        live_setup_id=sid,
        rest_exchange_confirmed_flat=exchange_flat,
    )
    perf_log(
        "hlm.reset.drawing_purge",
        t0=t_purge,
        request_id=request_id,
        symbol=sym,
        removed_count=purged.get("removed_count"),
    )

    t_prev = time.perf_counter()
    removed_preview_files: list[str] = []
    if exchange_flat:
        removed_preview_files = _purge_symbol_preview_files(symbol=sym, backup_dir=backup_dir)
    preview_deleted = bool(removed_preview_files) or delete_preview(sym, sid, root=resolve_live_preview_dir())
    perf_log(
        "hlm.reset.preview_discard",
        t0=t_prev,
        request_id=request_id,
        symbol=sym,
        preview_discarded=preview_deleted,
    )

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

    from .hlm_live_setup_reset_state_v1 import record_setup_reset_state

    t_epoch = time.perf_counter()
    record_setup_reset_state(
        sym,
        sid,
        setup_reset_epoch=stamp,
        preserved_preferences=preserved,
        reset_complete=True,
    )
    perf_log("hlm.reset.epoch_persist", t0=t_epoch, request_id=request_id, symbol=sym, setup_reset_epoch=stamp)

    from .hlm_hedge_service_v1 import hlm_status
    from .hlm_manual_sim_service_v1 import sim_status_payload

    t_snap = time.perf_counter()
    snap = session.snapshot()
    snap["hlm"] = hlm_status(session, symbol=sym)
    try:
        snap["sim_lab"] = sim_status_payload(sym)
    except Exception:
        pass
    perf_log("hlm.reset.snapshot_build", t0=t_snap, request_id=request_id, symbol=sym)

    from .hlm_live_setup_reset_state_v1 import live_setup_reset_authority_payload

    response = {
        "ok": True,
        "symbol": sym,
        "hedge_setup_id": setup,
        "live_setup_id": sid,
        "setup_reset_epoch": stamp,
        "live_setup_reset_authority": live_setup_reset_authority_payload(sym, sid),
        "backup_dir": str(backup_dir),
        "hedge_hline_archive": str(archive_path),
        "preview_discarded": preview_deleted,
        "discarded_preview_id": discarded_preview_id,
        "removed_sim_hedge_lines": purged.get("removed_count"),
        "removed_drawing_ids": purged.get("removed_drawing_ids"),
        "removed_sim_lab_artifacts": removed_lab,
        "preserved_preferences": preserved,
        "flat_gate": gate,
        "chart_reload_recommended": True,
        "exchange_writes": 0,
        "actual_exchange_writes": 0,
        "snapshot": snap,
    }
    from .hlm_v2_chart_line_dashboard_integration_v1 import merge_v2_reset_metadata

    merge_v2_reset_metadata(
        response,
        preview=preview,
        session_doc=None,
        body={**body, "live_setup_id": sid},
        gate_ok=bool(gate.get("ok")),
        gate_blockers=tuple(gate.get("blockers") or ()),
    )
    try:
        snap_bytes = len(json.dumps(response, default=str).encode("utf-8"))
    except Exception:
        snap_bytes = 0
    perf_log(
        "hlm.reset.response",
        request_id=request_id,
        symbol=sym,
        snapshot_bytes=snap_bytes,
        removed_drawing_count=len(purged.get("removed_drawing_ids") or []),
    )
    return response