"""REAL Limit entry — terminal outcomes (exchange cancel/fill) vs local session ownership."""

from __future__ import annotations

import json
import os
import shutil
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_live_entry_dedup_v1 import matching_setup_open_orders
from .hlm_live_order_terminal_v1 import OPEN_STATUSES, TERMINAL_STATUSES, _norm_status, resolve_order_terminal
from .hlm_live_pending_entry_v1 import pending_entry_session_active
from .hlm_live_real_audit_v1 import append_audit_event

EntryTerminalOutcome = Literal[
    "open",
    "filled",
    "cancelled_no_fill",
    "cancelled_after_partial",
    "rejected",
    "unknown",
]


def _utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _file_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _entry_row(session: dict[str, Any]) -> dict[str, Any]:
    return dict((session.get("order_map") or {}).get(LIVE_ENTRY_REF) or {})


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


def classify_entry_terminal(
    *,
    history_row: dict[str, Any] | None,
    terminal_probe: dict[str, Any] | None,
    open_row: dict[str, Any] | None,
    long_qty: Decimal,
) -> tuple[EntryTerminalOutcome, dict[str, Any]]:
    meta: dict[str, Any] = {"long_qty": format(long_qty, "f")}
    row = history_row
    if row is None and terminal_probe and terminal_probe.get("terminal_confirmed"):
        row = (terminal_probe.get("row") or {}).get("raw") or terminal_probe.get("row")
        if isinstance(row, dict) and "orderStatus" not in row and row.get("order_status"):
            row = {
                "orderId": row.get("order_id"),
                "orderLinkId": row.get("order_link_id"),
                "orderStatus": row.get("order_status"),
                "cumExecQty": row.get("cum_exec_qty"),
                "leavesQty": row.get("leaves_qty"),
            }

    if open_row and not row:
        st = _norm_status(str(open_row.get("orderStatus") or ""))
        if st in OPEN_STATUSES or st not in TERMINAL_STATUSES:
            meta["order_status"] = open_row.get("orderStatus")
            return "open", meta

    if not row:
        if terminal_probe and not terminal_probe.get("terminal_confirmed"):
            meta["reason"] = terminal_probe.get("reason") or "no_terminal_proof"
            return "unknown", meta
        return "unknown", meta

    st = _norm_status(str(row.get("orderStatus") or ""))
    cum = Decimal(str(row.get("cumExecQty") or "0"))
    meta.update(
        {
            "order_id": row.get("orderId"),
            "order_link_id": row.get("orderLinkId"),
            "order_status": row.get("orderStatus"),
            "cancel_type": row.get("cancelType"),
            "price": row.get("price"),
            "qty": row.get("qty"),
            "cum_exec_qty": row.get("cumExecQty"),
            "leaves_qty": row.get("leavesQty"),
        }
    )

    if st == "filled" or (long_qty > 0 and cum > 0 and st not in ("cancelled", "rejected")):
        return "filled", meta
    if st in ("cancelled", "deactivated"):
        if cum > 0:
            return "cancelled_after_partial", meta
        return "cancelled_no_fill", meta
    if st in ("rejected",):
        return "rejected", meta
    if st in OPEN_STATUSES:
        return "open", meta
    if st == "partiallyfilledcanceled":
        if cum > 0:
            return "cancelled_after_partial", meta
        return "cancelled_no_fill", meta
    if st in TERMINAL_STATUSES:
        if cum > 0:
            return "cancelled_after_partial", meta
        return "rejected", meta
    return "unknown", meta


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
    from .hlm_live_real_store_v1 import resolve_real_exec_dir, save_real_session
    from .hlm_live_store_v1 import save_preview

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
    omap = dict(session.get("order_map") or {})
    _archive_terminal_entry(session, mapping=mapping, outcome=outcome, meta=meta)
    omap.pop(LIVE_ENTRY_REF, None)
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
        import os

        from fixed_cycle_hedge_bot.hlm_symbol_execution_guard_v1 import write_guard_symbol

        from .hlm_live_real_store_v1 import resolve_real_exec_dir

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
    from .hlm_live_entry_submit_v1 import EntrySubmitStatus
    from .hlm_live_real_store_v1 import resolve_real_exec_dir, save_real_session
    from .hlm_live_store_v1 import save_preview

    sym = symbol.upper()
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
        omap[LIVE_ENTRY_REF] = row
        session["order_map"] = omap

    terminal = resolve_order_terminal(
        om,
        symbol=sym,
        order_id=row.get("order_id") or None,
        order_link_id=row.get("order_link_id") or None,
        timeout=3.0,
        poll_sec=0.2,
    )
    outcome, meta = classify_entry_terminal(
        history_row=hist,
        terminal_probe=terminal,
        open_row=open_row,
        long_qty=long_qty,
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
            omap[LIVE_ENTRY_REF] = row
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

    if outcome == "filled" or (outcome == "cancelled_after_partial" and long_qty > 0):
        if outcome == "filled" and long_qty <= 0 and short_qty <= 0 and not open_row:
            out["deferred_flat_position_reconcile"] = True
            return out
        session["entry_submit_status"] = "ORDER_CONFIRMED"
        session["real_session_active"] = True
        session["pending_entry_session_active"] = False
        if meta.get("order_id"):
            row["order_id"] = str(meta["order_id"])
            omap = dict(session.get("order_map") or {})
            omap[LIVE_ENTRY_REF] = row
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
    from .hlm_live_orphan_entry_recovery_v1 import prefetch_exchange_snapshot
    from .hlm_live_real_execution_v1 import HlmLiveRealExecutor
    from .hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir
    from .hlm_live_store_v1 import load_preview, resolve_live_preview_dir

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