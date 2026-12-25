"""REAL Limit entry — terminal outcomes (exchange cancel/fill) vs local session ownership."""

from __future__ import annotations

import json
import os
import shutil
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from hlm.execution.execution_runtime_ports import execution_runtime_ports
from hlm.persistence.real_session_store import load_real_session, resolve_real_exec_dir, save_real_session
from hlm.reconciliation.entry_terminal_classify import classify_entry_terminal
from hlm.reconciliation.order_terminal_polling import resolve_order_terminal
from hlm.reconciliation.reconciliation_runtime_ports import (
    append_audit_event,
    load_preview,
    matching_setup_open_orders,
    pending_entry_session_active,
    prefetch_exchange_snapshot,
    resolve_live_preview_dir,
    save_preview,
    write_guard_symbol,
)

EntryTerminalOutcome = Literal[
    "open",
    "filled",
    "cancelled_no_fill",
    "cancelled_after_partial",
    "rejected",
    "unknown",
]


def _live_entry_ref() -> str:
    ref = execution_runtime_ports().live_entry_ref
    return ref if ref else "ll-entry"


def _utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _file_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _entry_row(session: dict[str, Any]) -> dict[str, Any]:
    return dict((session.get("order_map") or {}).get(_live_entry_ref()) or {})


def _parse_hist_info(row: Any) -> dict[str, Any] | None:
    if not row:
        return None
    info = row.get("info") if isinstance(row, dict) and row.get("info") else row
    return info if isinstance(info, dict) else None


def fetch_entry_history_row(
    order_manager: Any,
    *,
    symbol: str,
    order_id: str | None,
    order_link_id: str | None,
) -> dict[str, Any] | None:
    sym = symbol.upper()
    oid = str(order_id or "").strip() or None
    link = str(order_link_id or "").strip() or None
    if not oid and not link:
        return None
    try:
        rows = list(
            order_manager.fetch_order_history(
                sym,
                category="linear",
                order_id=oid,
                order_link_id=link if not oid else None,
                limit=5,
            )
            or []
        )
    except Exception:
        rows = []
    for row in rows:
        info = _parse_hist_info(row)
        if info:
            return info
    return None


def needs_entry_lifecycle_reconcile(session: dict[str, Any] | None) -> bool:
    if not session or session.get("entry_submit_inflight"):
        return False
    if pending_entry_session_active(session):
        return True
    row = _entry_row(session)
    status = str(session.get("entry_submit_status") or "")
    writes = int(session.get("last_entry_actual_exchange_writes") or 0)
    if status == "UNKNOWN_RECONCILIATION_REQUIRED":
        return True
    if row and writes > 0 and status in ("DEFINITIVELY_REJECTED", "UNKNOWN_RECONCILIATION_REQUIRED"):
        if session.get("real_session_active") or row.get("order_id") or row.get("order_link_id"):
            return True
    if session.get("real_session_active") and row and status == "DEFINITIVELY_REJECTED" and writes > 0:
        return True
    if row and session.get("entry_terminal_reconcile_required"):
        return True
    return False


def _session_backup_path(exec_root: Path, sym: str, live_setup_id: str) -> Path:
    backup_dir = exec_root / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    fname = f"{sym}_{live_setup_id.replace('/', '_')}_real_exec.json"
    return backup_dir / f"pre_p1ha_terminal_entry_{fname}.{_file_stamp()}"


def _archive_terminal_entry(session: dict[str, Any], *, mapping: dict[str, Any], outcome: str, meta: dict[str, Any]) -> None:
    archives = list(session.get("terminal_entry_records") or [])
    archives.append(
        {
            "archived_at": _utc_stamp(),
            "outcome": outcome,
            "order_id": meta.get("order_id") or mapping.get("order_id"),
            "order_link_id": meta.get("order_link_id") or mapping.get("order_link_id"),
            "limit_price": meta.get("price") or mapping.get("confirmed_limit_price"),
            "cum_exec_qty": meta.get("cum_exec_qty"),
            "cancel_type": meta.get("cancel_type"),
        }
    )
    session["terminal_entry_records"] = archives[-20:]
    used_gen = int(session.get("entry_order_link_generation") or 1)
    session["entry_order_link_generation"] = used_gen + 1


def atomic_release_mapped_entry(
    session: dict[str, Any],
    *,
    preview: dict[str, Any] | None,
    outcome: str,
    meta: dict[str, Any],
    mapping: dict[str, Any],
    persist_preview: bool = False,
    preview_root: Any = None,
    exec_root: Path | None = None,
) -> None:
    """Archive order_map, terminal status, and bump generation in one coherent write."""
    _release_entry_ownership(
        session,
        preview=preview,
        outcome=outcome,
        meta=meta,
        mapping=mapping,
    )
    root = exec_root or resolve_real_exec_dir()
    save_real_session(session, root=root)
    if persist_preview and preview is not None and preview_root is not None:
        save_preview(preview, root=preview_root)


def _release_entry_ownership(
    session: dict[str, Any],
    *,
    preview: dict[str, Any] | None,
    outcome: str,
    meta: dict[str, Any],
    mapping: dict[str, Any],
) -> None:
    live_entry_ref = _live_entry_ref()
    omap = dict(session.get("order_map") or {})
    _archive_terminal_entry(session, mapping=mapping, outcome=outcome, meta=meta)
    omap.pop(live_entry_ref, None)
    session["order_map"] = omap
    session["real_session_active"] = False
    session["pending_entry_session_active"] = False
    session["entry_cancelled"] = False
    session["entry_amend_inflight"] = False
    session["entry_submit_status"] = "ENTRY_TERMINAL_CANCELLED"
    session["entry_terminal_outcome"] = outcome
    session["entry_terminal_reconciled_at"] = _utc_stamp()
    if meta.get("order_id"):
        session["last_terminal_entry_order_id"] = str(meta["order_id"])
    if meta.get("price"):
        session["entry_limit_price_exchange"] = str(meta["price"])
    session.pop("entry_terminal_reconcile_required", None)
    if preview is not None:
        preview["real_session_active"] = False
        preview["pending_entry_session_active"] = False


def _maybe_release_symbol_guard(session: dict[str, Any], *, symbol: str, live_setup_id: str) -> None:
    if session.get("real_session_active") or pending_entry_session_active(session):
        return
    if _entry_row(session):
        return
    try:
        root = resolve_real_exec_dir()
        os.environ.setdefault("HLM_LIVE_REAL_EXEC_DATA_DIR", str(root))
        write_guard_symbol(symbol=symbol.upper(), setup_id=live_setup_id.replace("-live", ""), live_armed=False)
    except Exception:
        pass


def reconcile_entry_lifecycle_session(
    *,
    symbol: str,
    live_setup_id: str,
    session: dict[str, Any],
    executor: Any,
    preview: dict[str, Any] | None = None,
    preview_root: Any = None,
    persist_preview: bool = False,
    exec_root: Path | None = None,
    operator: str = "hlm_entry_lifecycle",
) -> dict[str, Any]:
    sym = symbol.upper()
    live_entry_ref = _live_entry_ref()
    out: dict[str, Any] = {"ok": True, "actual_exchange_writes": 0, "symbol": sym, "live_setup_id": live_setup_id}
    if not needs_entry_lifecycle_reconcile(session) and not _entry_row(session):
        out["skipped"] = "no_reconcile_needed"
        return out

    row = _entry_row(session)
    if not row and not session.get("real_session_active"):
        out["skipped"] = "no_entry_mapping"
        return out

    om = executor._om_or_load() if hasattr(executor, "_om_or_load") else executor
    long_qty = Decimal("0")
    short_qty = Decimal("0")
    try:
        rec = executor.reconcile_positions(symbol=sym)
        positions = rec.get("positions")
        rows: list[dict[str, Any]] = []
        if isinstance(positions, dict) and positions.get("ok"):
            rows = list(positions.get("long") or []) + list(positions.get("short") or [])
        for r in rows:
            idx = int(r.get("positionIdx") or 0)
            sz = Decimal(str(r.get("size") or r.get("qty") or "0"))
            if idx == 1:
                long_qty = sz
            if idx == 2:
                short_qty = sz
    except Exception as exc:
        out["position_probe_error"] = str(exc)[:120]

    open_rows: list[dict[str, Any]] = []
    try:
        open_rows = list(om.fetch_open_orders(sym, category="linear") or [])
    except Exception:
        pass
    open_norm = [_parse_hist_info(x) or x for x in open_rows]
    open_norm = [x for x in open_norm if isinstance(x, dict)]
    matched = matching_setup_open_orders(open_norm, setup_id=live_setup_id, entry_row=row)
    open_row = matched[0] if matched else None

    oid = str(row.get("order_id") or "").strip() or None
    link = str(row.get("order_link_id") or "").strip() or None
    hist = fetch_entry_history_row(om, symbol=sym, order_id=oid, order_link_id=link)
    if hist and not oid:
        row["order_id"] = str(hist.get("orderId") or "")
        omap = dict(session.get("order_map") or {})
        omap[live_entry_ref] = row
        session["order_map"] = omap

    terminal = resolve_order_terminal(
        om,
        symbol=sym,
        order_id=row.get("order_id") or None,
        order_link_id=row.get("order_link_id") or None,
        timeout=3.0,
        poll_sec=0.2,
    )
    from hlm.core.state_machine.session_primary_side import primary_side_from_session_doc

    primary_side = primary_side_from_session_doc(session)
    primary_qty = short_qty if primary_side == "short" else long_qty

    outcome, meta = classify_entry_terminal(
        history_row=hist,
        terminal_probe=terminal,
        open_row=open_row,
        long_qty=primary_qty,
    )
    out["terminal_outcome"] = outcome
    out["terminal_meta"] = meta
    out["terminal_probe"] = {k: terminal.get(k) for k in ("terminal_confirmed", "status", "reason", "via") if k in terminal}

    root = exec_root or resolve_real_exec_dir()
    path = root / f"{sym}_{live_setup_id.replace('/', '_')}_real_exec.json"

    if outcome == "unknown":
        session["entry_terminal_reconcile_required"] = True
        save_real_session(session, root=root)
        out["ok"] = False
        out["blocked"] = True
        out["reason"] = "entry_terminal_unknown"
        return out

    if outcome == "open":
        if hist:
            row["order_id"] = str(hist.get("orderId") or row.get("order_id") or "")
            if hist.get("price"):
                row["confirmed_limit_price"] = str(hist["price"])
            omap = dict(session.get("order_map") or {})
            omap[live_entry_ref] = row
            session["order_map"] = omap
        session["entry_submit_status"] = "EXCHANGE_ACCEPTED"
        session["pending_entry_session_active"] = True
        session["real_session_active"] = False
        session.pop("entry_terminal_reconcile_required", None)
        save_real_session(session, root=root)
        if preview is not None:
            preview["pending_entry_session_active"] = True
            preview["real_session_active"] = False
            if preview_root is not None and persist_preview:
                save_preview(preview, root=preview_root)
        return out

    if outcome == "filled" or (outcome == "cancelled_after_partial" and primary_qty > 0):
        if outcome == "filled" and long_qty <= 0 and short_qty <= 0 and not open_row:
            out["deferred_flat_position_reconcile"] = True
            return out
        session["entry_submit_status"] = "ORDER_CONFIRMED"
        session["real_session_active"] = True
        session["pending_entry_session_active"] = False
        if meta.get("order_id"):
            row["order_id"] = str(meta["order_id"])
            omap = dict(session.get("order_map") or {})
            omap[live_entry_ref] = row
            session["order_map"] = omap
        session.pop("entry_terminal_reconcile_required", None)
        save_real_session(session, root=root)
        if preview is not None:
            preview["real_session_active"] = True
            preview["pending_entry_session_active"] = False
            if preview_root is not None and persist_preview:
                save_preview(preview, root=preview_root)
        return out

    if outcome in ("cancelled_no_fill", "rejected") and long_qty <= 0 and short_qty <= 0 and not open_row:
        backup_path = None
        if path.is_file():
            backup_path = _session_backup_path(root, sym, live_setup_id)
            shutil.copy2(path, backup_path)
        mapping = dict(_entry_row(session))
        _release_entry_ownership(session, preview=preview, outcome=outcome, meta=meta, mapping=mapping)
        _maybe_release_symbol_guard(session, symbol=sym, live_setup_id=live_setup_id)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(session, indent=2), encoding="utf-8")
        os.replace(tmp, path)
        if preview is not None and preview_root is not None and persist_preview:
            save_preview(preview, root=preview_root)
        append_audit_event(
            symbol=sym,
            live_setup_id=live_setup_id,
            event_type="entry_terminal_cancel_reconciled",
            payload={
                "operator": operator,
                "outcome": outcome,
                "meta": meta,
                "removed_mapping": mapping,
                "backup_path": str(backup_path) if backup_path else None,
                "actual_exchange_writes": 0,
            },
        )
        out["released"] = True
        out["backup_path"] = str(backup_path) if backup_path else None
        return out

    session["entry_terminal_reconcile_required"] = True
    save_real_session(session, root=root)
    out["ok"] = False
    out["reason"] = "entry_terminal_not_actionable"
    out["blocked"] = True
    return out


def recover_terminal_cancelled_entry_operator(
    *,
    symbol: str,
    live_setup_id: str,
    operator: str,
    reason: str,
    exchange_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Operator-approved one-shot recovery (session files only, no exchange writes)."""
    from hlm.execution.real_executor import HlmLiveRealExecutor

    sym = symbol.upper()
    root = resolve_real_exec_dir()
    session = load_real_session(sym, live_setup_id, root=root) or {}
    snap = exchange_snapshot or prefetch_exchange_snapshot(sym, live_setup_id, session)
    if int(snap.get("entry_open_matches") or 0) > 0:
        return {
            "ok": False,
            "blocked": True,
            "reason": "exchange_entry_order_still_open",
            "exchange_snapshot": snap,
        }
    if float(snap.get("long_qty") or 0) > 0 or float(snap.get("short_qty") or 0) > 0:
        return {"ok": False, "blocked": True, "reason": "position_not_flat", "exchange_snapshot": snap}

    prow = resolve_live_preview_dir()
    preview = load_preview(sym, live_setup_id, root=prow)
    ex = HlmLiveRealExecutor()
    session["entry_terminal_reconcile_required"] = True
    out = reconcile_entry_lifecycle_session(
        symbol=sym,
        live_setup_id=live_setup_id,
        session=session,
        executor=ex,
        preview=preview,
        preview_root=prow,
        persist_preview=True,
        exec_root=root,
        operator=operator,
    )
    out["exchange_snapshot"] = snap
    out["recovery_reason"] = reason
    return out


def resolve_entry_order_link_generation(session: dict[str, Any] | None) -> int:
    if not session:
        return 1
    try:
        return max(1, int(session.get("entry_order_link_generation") or 1))
    except (TypeError, ValueError):
        return 1


__all__ = [
    "EntryTerminalOutcome",
    "_maybe_release_symbol_guard",
    "_parse_hist_info",
    "atomic_release_mapped_entry",
    "fetch_entry_history_row",
    "needs_entry_lifecycle_reconcile",
    "reconcile_entry_lifecycle_session",
    "recover_terminal_cancelled_entry_operator",
    "resolve_entry_order_link_generation",
]