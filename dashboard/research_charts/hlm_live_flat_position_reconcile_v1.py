"""REAL session — flat book lifecycle (position closed, orders clear, release ownership)."""

from __future__ import annotations

import json
import os
import shutil
from decimal import Decimal
from pathlib import Path
from typing import Any

from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_live_entry_dedup_v1 import matching_setup_open_orders
from .hlm_live_entry_terminal_reconcile_v1 import fetch_entry_history_row
from .hlm_live_pending_entry_v1 import pending_entry_session_active
from .hlm_live_real_audit_v1 import append_audit_event

FLAT_RECONCILE_STATUS = "ENTRY_POSITION_FLAT_RECONCILED"
FLAT_OUTCOME = "position_flat_externally"


def _entry_row(session: dict[str, Any]) -> dict[str, Any]:
    return dict((session.get("order_map") or {}).get(LIVE_ENTRY_REF) or {})


def _utc_stamp() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _file_stamp() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _qty_sizes(positions_bundle: dict[str, Any] | None) -> tuple[Decimal, Decimal]:
    if not positions_bundle or not positions_bundle.get("ok"):
        return Decimal("-1"), Decimal("-1")
    long_q = Decimal("0")
    short_q = Decimal("0")
    for row in positions_bundle.get("long") or []:
        long_q = Decimal(str(row.get("size") or "0"))
    for row in positions_bundle.get("short") or []:
        short_q = Decimal(str(row.get("size") or "0"))
    return long_q, short_q


def build_flat_reconcile_snapshot(
    *,
    symbol: str,
    live_setup_id: str,
    session: dict[str, Any],
    positions_bundle: dict[str, Any] | None = None,
    open_orders_bundle: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compose exchange snapshot for flat decisions (reuses caller bundles when provided)."""
    from .hlm_live_orphan_entry_recovery_v1 import prefetch_exchange_snapshot

    sym = symbol.upper()
    if positions_bundle is not None and open_orders_bundle is not None:
        long_q, short_q = _qty_sizes(positions_bundle)
        orders = list(open_orders_bundle.get("orders") or []) if open_orders_bundle.get("ok") else []
        entry_row = _entry_row(session)
        matched = matching_setup_open_orders(orders, setup_id=live_setup_id, entry_row=entry_row)
        snap = {
            "ok": bool(positions_bundle.get("ok") and open_orders_bundle.get("ok")),
            "symbol": sym,
            "long_qty": float(long_q) if long_q >= 0 else None,
            "short_qty": float(short_q) if short_q >= 0 else None,
            "open_orders_total": len(orders),
            "entry_open_matches": len(matched),
            "setup_open_orders": len([o for o in orders if str(o.get("orderLinkId") or "").startswith("h:")]),
            "positions_ok": bool(positions_bundle.get("ok")),
            "open_orders_ok": bool(open_orders_bundle.get("ok")),
            "order_writes_disabled": True,
            "source": "bundled",
        }
        return snap
    return prefetch_exchange_snapshot(sym, live_setup_id, session)


def assess_flat_release_eligibility(
    *,
    session: dict[str, Any],
    exchange_snapshot: dict[str, Any],
) -> dict[str, Any]:
    """Fail-closed flat release rules (entry-only + full hedge)."""
    if session.get("entry_submit_inflight"):
        return {"ok": False, "blocked": True, "reason": "entry_submit_inflight"}
    if session.get("entry_amend_inflight"):
        return {"ok": False, "blocked": True, "reason": "entry_amend_inflight"}
    if not exchange_snapshot.get("ok"):
        return {
            "ok": False,
            "blocked": True,
            "reason": "incomplete_exchange_snapshot",
            "snapshot": exchange_snapshot,
        }
    if exchange_snapshot.get("long_qty") is None or exchange_snapshot.get("short_qty") is None:
        return {"ok": False, "blocked": True, "reason": "position_snapshot_missing"}

    long_q = Decimal(str(exchange_snapshot.get("long_qty") or "0"))
    short_q = Decimal(str(exchange_snapshot.get("short_qty") or "0"))
    if long_q > 0 or short_q > 0:
        return {
            "ok": False,
            "blocked": True,
            "reason": "position_not_flat",
            "long_qty": format(long_q, "f"),
            "short_qty": format(short_q, "f"),
        }
    open_total = int(exchange_snapshot.get("open_orders_total") or 0)
    entry_open = int(exchange_snapshot.get("entry_open_matches") or 0)
    if open_total > 0 or entry_open > 0:
        return {
            "ok": False,
            "blocked": True,
            "reason": "open_orders_remain",
            "open_orders_total": open_total,
            "entry_open_matches": entry_open,
        }
    return {"ok": True, "blocked": False, "reason": "flat_confirmed"}


def needs_flat_position_lifecycle_reconcile(session: dict[str, Any] | None) -> bool:
    if not session or session.get("entry_submit_inflight") or session.get("entry_amend_inflight"):
        return False
    if not session.get("real_session_active"):
        return False
    if pending_entry_session_active(session):
        return False
    status = str(session.get("entry_submit_status") or "")
    if status == FLAT_RECONCILE_STATUS:
        return False
    if status not in ("ORDER_CONFIRMED",):
        return False
    return True


def can_skip_flat_reconcile_on_priority_confirmed_long(
    *,
    priority_ws_fill: bool,
    promoted_long_qty: Decimal,
    session: dict[str, Any],
) -> bool:
    """Skip flat REST snapshot when WS/pending reconcile already proved a non-flat long.

    Flat release requires ``long_qty == 0`` (``assess_flat_release_eligibility``); deferral is
    safe on the priority fill hot path only while confirmed long > 0.
    """
    if not priority_ws_fill:
        return False
    if promoted_long_qty <= 0:
        return False
    if not session or pending_entry_session_active(session):
        return False
    if not session.get("real_session_active"):
        return False
    if not needs_flat_position_lifecycle_reconcile(session):
        return False
    return True


def _session_backup_path(exec_root: Path, sym: str, live_setup_id: str, *, prefix: str) -> Path:
    backup_dir = exec_root / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    fname = f"{sym}_{live_setup_id.replace('/', '_')}_real_exec.json"
    return backup_dir / f"{prefix}_{fname}.{_file_stamp()}"


def _archive_generation_terminal_state(session: dict[str, Any], *, mapping: dict[str, Any], meta: dict[str, Any]) -> None:
    gen = int(session.get("entry_order_link_generation") or 1)
    archives = list(session.get("terminal_entry_records") or [])
    archives.append(
        {
            "archived_at": _utc_stamp(),
            "outcome": meta.get("outcome") or FLAT_OUTCOME,
            "entry_order_link_generation": gen,
            "order_id": meta.get("order_id") or mapping.get("order_id"),
            "order_link_id": meta.get("order_link_id") or mapping.get("order_link_id"),
            "limit_price": meta.get("price") or mapping.get("confirmed_limit_price"),
            "cum_exec_qty": meta.get("cum_exec_qty"),
            "prior_session_terminal_outcome": session.get("entry_terminal_outcome"),
            "prior_entry_submit_status": session.get("entry_submit_status"),
        }
    )
    session["terminal_entry_records"] = archives[-20:]
    session["entry_order_link_generation"] = gen + 1


def _terminalize_hedge_lifecycle_on_flat(session: dict[str, Any], *, exchange_snapshot: dict[str, Any]) -> None:
    lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
    if not lc.get("hedge_state") and not lc.get("hedge_order_id"):
        return
    archives = list(session.get("terminal_hedge_records") or [])
    archives.append(
        {
            "archived_at": _utc_stamp(),
            "outcome": FLAT_OUTCOME,
            "hedge_state": lc.get("hedge_state"),
            "hedge_order_id": lc.get("hedge_order_id"),
            "hedge_order_link_id": lc.get("hedge_order_link_id"),
            "exchange_snapshot": {
                "long_qty": exchange_snapshot.get("long_qty"),
                "short_qty": exchange_snapshot.get("short_qty"),
                "open_orders_total": exchange_snapshot.get("open_orders_total"),
            },
        }
    )
    session["terminal_hedge_records"] = archives[-20:]
    session["hedge_lifecycle_p1hfg"] = {
        "schema": "p1hfg_v1",
        "hedge_state": None,
        "tp_state": None,
        "hedge_cum_filled_qty": "0",
        "tp_submitted_qty": None,
        "first_tp_done": False,
        "blockers": [],
        "timing": {},
    }
    omap = dict(session.get("order_map") or {})
    for ref in list(omap.keys()):
        if ref != LIVE_ENTRY_REF:
            omap.pop(ref, None)
    session["order_map"] = omap


def _apply_flat_session_release(
    session: dict[str, Any],
    *,
    preview: dict[str, Any] | None,
    mapping: dict[str, Any],
    meta: dict[str, Any],
    exchange_snapshot: dict[str, Any] | None = None,
) -> None:
    _archive_generation_terminal_state(session, mapping=mapping, meta=meta)
    session["trade_generation"] = int(session.get("trade_generation") or 1) + 1
    pi = dict(session.get("pending_intent") or {}) if session.get("pending_intent") else None
    if pi and str(pi.get("status") or "") == "pending":
        pi["status"] = "discarded"
        pi["outcome"] = "trade_retired_flat_reconcile"
        session["pending_intent"] = pi
    else:
        session.pop("pending_intent", None)
    if exchange_snapshot:
        _terminalize_hedge_lifecycle_on_flat(session, exchange_snapshot=exchange_snapshot)
    omap = dict(session.get("order_map") or {})
    omap.pop(LIVE_ENTRY_REF, None)
    session["order_map"] = omap
    from .hlm_live_entry_fill_authority_v1 import clear_obsolete_real_entry_fill_fields

    clear_obsolete_real_entry_fill_fields(session)
    session["real_session_active"] = False
    session["pending_entry_session_active"] = False
    session["entry_cancelled"] = False
    session["entry_amend_inflight"] = False
    session["entry_submit_status"] = FLAT_RECONCILE_STATUS
    session["entry_terminal_outcome"] = FLAT_OUTCOME
    session["entry_terminal_reconciled_at"] = _utc_stamp()
    session.pop("entry_terminal_reconcile_required", None)
    if meta.get("order_id"):
        session["last_terminal_entry_order_id"] = str(meta["order_id"])
    if preview is not None:
        from .hlm_hedge_schema_v1 import EXECUTION_STATUS_DRAFT

        preview["real_session_active"] = False
        preview["pending_entry_session_active"] = False
        ref = dict(preview.get("exchange_snapshot_ref") or {})
        ref["long_qty"] = "0"
        ref["short_qty"] = "0"
        ref["long_avg"] = None
        ref["open_orders_count"] = 0
        ref["conditional_orders_count"] = 0
        preview["exchange_snapshot_ref"] = ref
        rd = dict(preview.get("readiness") or {})
        rd["long_size"] = "0"
        rd["short_size"] = "0"
        rd["open_orders_count"] = 0
        rd["conditional_orders_count"] = 0
        preview["readiness"] = rd
        for line in preview.get("action_lines") or []:
            if not isinstance(line, dict):
                continue
            line.pop("exchange_order_id", None)
            line.pop("exchange_trigger_price", None)
            line["exchange_status"] = EXECUTION_STATUS_DRAFT
    try:
        from .hlm_central_state_snapshot_v1 import apply_central_state_snapshot_dual_write

        apply_central_state_snapshot_dual_write(session)
    except Exception:
        pass
    try:
        from .hlm_worker_engine_v1 import retire_worker_trade_for_completed_session

        retire_worker_trade_for_completed_session(
            session,
            reason="flat_position_reconcile",
            executor=None,
        )
    except Exception:
        pass


def _release_stale_hedge_drawings_after_flat_persist(
    session: dict[str, Any],
    *,
    preview: dict[str, Any] | None,
    workspace: Any | None,
    open_orders: list[dict[str, Any]] | None = None,
    executor: Any | None = None,
    exchange_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Run ownership release only after flat session is persisted (session dict authoritative)."""
    if workspace is None or preview is None:
        return None
    sym = str(session.get("symbol") or preview.get("symbol") or "").upper()
    sid = str(session.get("live_setup_id") or preview.get("live_setup_id") or "")
    if not sym or not sid:
        return None
    from .hlm_live_drawing_ownership_release_v1 import release_stale_real_hedge_drawings_for_preview

    orders = open_orders
    if orders is None and exchange_snapshot is not None:
        orders = []
    return release_stale_real_hedge_drawings_for_preview(
        workspace,
        symbol=sym,
        live_setup_id=sid,
        session=session,
        preview=preview,
        open_orders=orders,
        executor=executor,
        operator="hlm_flat_position_reconcile",
    )


def _maybe_release_symbol_guard(session: dict[str, Any], *, symbol: str, live_setup_id: str) -> None:
    if session.get("real_session_active") or pending_entry_session_active(session):
        return
    if _entry_row(session):
        return
    try:
        from fixed_cycle_hedge_bot.hlm_symbol_execution_guard_v1 import write_guard_symbol

        from .hlm_live_real_store_v1 import resolve_real_exec_dir

        root = resolve_real_exec_dir()
        os.environ.setdefault("HLM_LIVE_REAL_EXEC_DATA_DIR", str(root))
        write_guard_symbol(symbol=symbol.upper(), setup_id=live_setup_id.replace("-live", ""), live_armed=False)
    except Exception:
        pass


def _readonly_history_order_manager(executor: Any | None) -> Any:
    """GET /v5/order/history only — does not pass REAL write gate."""
    from .hlm_canonical_order_manager_v1 import load_canonical_order_manager

    try:
        return load_canonical_order_manager(require_credentials=True)
    except Exception:
        if executor is not None and hasattr(executor, "_om_or_load"):
            return executor._om_or_load()
        return executor


def _verify_entry_generation_filled(
    *,
    symbol: str,
    session: dict[str, Any],
    executor: Any,
    strict: bool,
) -> dict[str, Any]:
    """Optional fail-closed: mapped entry order was filled before flat release."""
    if not strict:
        return {"ok": True, "skipped": "not_strict"}
    row = _entry_row(session)
    if not row:
        return {"ok": True, "skipped": "no_mapping"}
    om = _readonly_history_order_manager(executor)
    if not hasattr(om, "fetch_order_history"):
        return {"ok": False, "blocked": True, "reason": "order_history_unavailable"}
    hist = fetch_entry_history_row(
        om,
        symbol=symbol,
        order_id=str(row.get("order_id") or "") or None,
        order_link_id=str(row.get("order_link_id") or "") or None,
    )
    if not hist:
        return {"ok": False, "blocked": True, "reason": "entry_history_missing"}
    st = str(hist.get("orderStatus") or "").lower()
    cum = Decimal(str(hist.get("cumExecQty") or "0"))
    if st != "filled" and cum <= 0:
        return {"ok": False, "blocked": True, "reason": "entry_not_proven_filled", "order_status": hist.get("orderStatus")}
    return {"ok": True, "history": hist}


def reconcile_flat_position_lifecycle_session(
    *,
    symbol: str,
    live_setup_id: str,
    session: dict[str, Any],
    executor: Any | None = None,
    preview: dict[str, Any] | None = None,
    preview_root: Any = None,
    persist_preview: bool = False,
    exec_root: Path | None = None,
    operator: str = "hlm_flat_position_lifecycle",
    exchange_snapshot: dict[str, Any] | None = None,
    positions_bundle: dict[str, Any] | None = None,
    open_orders_bundle: dict[str, Any] | None = None,
    strict_entry_fill_proof: bool = False,
    workspace: Any | None = None,
) -> dict[str, Any]:
    from .hlm_live_real_store_v1 import resolve_real_exec_dir, save_real_session
    from .hlm_live_store_v1 import save_preview

    sym = symbol.upper()
    out: dict[str, Any] = {"ok": True, "actual_exchange_writes": 0, "symbol": sym, "live_setup_id": live_setup_id}

    if not needs_flat_position_lifecycle_reconcile(session):
        if str(session.get("entry_submit_status") or "") == FLAT_RECONCILE_STATUS:
            out["skipped"] = "already_flat_reconciled"
        else:
            out["skipped"] = "no_flat_reconcile_needed"
        return out

    snap = exchange_snapshot or build_flat_reconcile_snapshot(
        symbol=sym,
        live_setup_id=live_setup_id,
        session=session,
        positions_bundle=positions_bundle,
        open_orders_bundle=open_orders_bundle,
    )
    out["exchange_snapshot"] = snap
    elig = assess_flat_release_eligibility(session=session, exchange_snapshot=snap)
    if not elig.get("ok"):
        out["ok"] = False
        out["blocked"] = bool(elig.get("blocked"))
        out["reason"] = elig.get("reason")
        return out

    mapping = dict(_entry_row(session))
    meta: dict[str, Any] = {"outcome": FLAT_OUTCOME, **mapping}
    if executor is not None:
        proof = _verify_entry_generation_filled(
            symbol=sym, session=session, executor=executor, strict=strict_entry_fill_proof
        )
        out["entry_fill_proof"] = proof
        if not proof.get("ok"):
            out["ok"] = False
            out["blocked"] = True
            out["reason"] = proof.get("reason")
            return out
        if proof.get("history"):
            h = proof["history"]
            meta.update(
                {
                    "order_id": h.get("orderId"),
                    "order_link_id": h.get("orderLinkId"),
                    "price": h.get("price"),
                    "cum_exec_qty": h.get("cumExecQty"),
                }
            )

    root = exec_root or resolve_real_exec_dir()
    path = root / f"{sym}_{live_setup_id.replace('/', '_')}_real_exec.json"
    backup_path = None
    if path.is_file():
        backup_path = _session_backup_path(root, sym, live_setup_id, prefix="pre_flat_position_reconcile")
        shutil.copy2(path, backup_path)

    open_rows = []
    if open_orders_bundle and open_orders_bundle.get("ok"):
        open_rows = list(open_orders_bundle.get("orders") or [])
    _apply_flat_session_release(
        session,
        preview=preview,
        mapping=mapping,
        meta=meta,
        exchange_snapshot=snap,
    )
    _maybe_release_symbol_guard(session, symbol=sym, live_setup_id=live_setup_id)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(session, indent=2), encoding="utf-8")
    os.replace(tmp, path)
    if preview is not None and preview_root is not None and persist_preview:
        save_preview(preview, root=preview_root)
    save_real_session(session, root=root)

    drawing_release = _release_stale_hedge_drawings_after_flat_persist(
        session,
        preview=preview,
        workspace=workspace,
        open_orders=open_rows,
        executor=executor,
        exchange_snapshot=snap,
    )
    if drawing_release:
        out["drawing_ownership_release"] = drawing_release

    append_audit_event(
        symbol=sym,
        live_setup_id=live_setup_id,
        event_type="entry_position_flat_reconciled",
        payload={
            "operator": operator,
            "outcome": FLAT_OUTCOME,
            "removed_mapping": mapping,
            "meta": meta,
            "exchange_snapshot": snap,
            "backup_path": str(backup_path) if backup_path else None,
            "entry_order_link_generation": session.get("entry_order_link_generation"),
            "actual_exchange_writes": 0,
        },
    )
    out["released"] = True
    out["backup_path"] = str(backup_path) if backup_path else None
    out["entry_submit_status"] = FLAT_RECONCILE_STATUS
    return out


def recover_flat_real_session_operator(
    *,
    symbol: str,
    live_setup_id: str,
    operator: str,
    reason: str,
    exchange_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One-shot operator recovery (session files + guard only)."""
    from .hlm_live_real_execution_v1 import HlmLiveRealExecutor
    from .hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir
    from .hlm_live_store_v1 import load_preview, resolve_live_preview_dir

    sym = symbol.upper()
    root = resolve_real_exec_dir()
    session = load_real_session(sym, live_setup_id, root=root) or {}
    snap = exchange_snapshot or build_flat_reconcile_snapshot(symbol=sym, live_setup_id=live_setup_id, session=session)
    prow = resolve_live_preview_dir()
    preview = load_preview(sym, live_setup_id, root=prow)
    from research_charts.workspace_session import get_workspace

    ex = HlmLiveRealExecutor()
    out = reconcile_flat_position_lifecycle_session(
        symbol=sym,
        live_setup_id=live_setup_id,
        session=session,
        executor=ex,
        preview=preview,
        preview_root=prow,
        persist_preview=True,
        exec_root=root,
        operator=operator,
        exchange_snapshot=snap,
        strict_entry_fill_proof=True,
        workspace=get_workspace(),
    )
    out["recovery_reason"] = reason
    return out


def maybe_flat_reconcile_at_worker_tick(
    *,
    symbol: str,
    live_setup_id: str,
    executor: Any,
    accounting_long: Decimal | int | float = 0,
    accounting_short: Decimal | int | float = 0,
) -> dict[str, Any] | None:
    """Early worker hook — skip dependent submits if session released."""
    from .hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir
    from .hlm_live_store_v1 import load_preview, resolve_live_preview_dir

    sym = symbol.upper()
    root = resolve_real_exec_dir()
    session = load_real_session(sym, live_setup_id, root=root) or {}
    if not needs_flat_position_lifecycle_reconcile(session):
        return None
    try:
        al = Decimal(str(accounting_long or "0"))
        ash = Decimal(str(accounting_short or "0"))
    except Exception:
        al = ash = Decimal("-1")
    if al > 0 or ash > 0:
        return None
    preview = load_preview(sym, live_setup_id, root=resolve_live_preview_dir())
    from research_charts.workspace_session import get_workspace

    return reconcile_flat_position_lifecycle_session(
        symbol=sym,
        live_setup_id=live_setup_id,
        session=session,
        executor=executor,
        preview=preview,
        preview_root=resolve_live_preview_dir(),
        persist_preview=True,
        exec_root=root,
        operator="hlm_worker_flat_reconcile",
        strict_entry_fill_proof=False,
        workspace=get_workspace(),
    )