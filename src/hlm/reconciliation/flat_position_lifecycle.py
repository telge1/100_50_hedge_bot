"""REAL session — flat book lifecycle (position closed, orders clear, release ownership)."""

from __future__ import annotations

import json
import os
import shutil
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from hlm.execution.execution_runtime_ports import execution_runtime_ports
from hlm.persistence.real_session_store import load_real_session, resolve_real_exec_dir, save_real_session
from hlm.positions.constants import CONFIRMED_ACTIVE, CONFIRMED_FLAT, CONFLICTING, READ_FAILED, STALE, UNKNOWN
from hlm.reconciliation.entry_terminal_reconcile import fetch_entry_history_row
from hlm.reconciliation.flat_position_authority_gate import (
    ingest_position_authority_from_bundles as _ingest_position_authority_from_bundles,
    positions_bundle_from_exchange_quantities,
    reconcile_position_authority_for_clean_start_gate,
    resolve_position_authority_for_session as _resolve_position_authority,
)
from hlm.reconciliation.reconciliation_runtime_ports import (
    accounting_deficits_for_session,
    append_audit_event,
    apply_central_state_snapshot_dual_write,
    apply_exchange_flat_accounting_pending,
    clear_obsolete_real_entry_fill_fields,
    emit_flat_reconcile_decision,
    execution_status_draft,
    flat_accounting_recovery_pending_status,
    get_order_observation,
    get_workspace,
    hlm_worker_engine_type,
    load_canonical_order_manager,
    load_preview,
    matching_setup_open_orders,
    observation_lifecycle_evidence,
    pending_entry_session_active,
    prefetch_exchange_snapshot,
    reconcile_historical_session_retirement,
    release_stale_real_hedge_drawings_for_preview,
    resolve_live_preview_dir,
    resolve_order_manager_for_accounting_recovery,
    retire_worker_trade_for_completed_session,
    save_preview,
    recover_attributed_external_position_closures,
    try_recover_session_accounting_deficits,
    worker_ledger_residual_qtys,
    write_guard_symbol,
)

FLAT_RECONCILE_STATUS = "ENTRY_POSITION_FLAT_RECONCILED"
FLAT_OUTCOME = "position_flat_externally"

_ACTIVE_ORDER_STATUSES = frozenset(
    {
        "New",
        "Created",
        "Untriggered",
        "Triggered",
        "PartiallyFilled",
        "Active",
    }
)

def _live_entry_ref() -> str:
    ref = execution_runtime_ports().live_entry_ref
    return ref if ref else "ll-entry"



def _entry_row(session: dict[str, Any]) -> dict[str, Any]:
    return dict((session.get("order_map") or {}).get(_live_entry_ref()) or {})


def _utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _file_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _qty_decimal(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        d = Decimal(str(val))
    except Exception:
        return None
    if not d.is_finite():
        return None
    return d


def sanitize_obsolete_terminal_metadata_on_active_entry(session: dict[str, Any]) -> bool:
    """Drop prior-generation flat terminal markers when a new trade is actively confirmed."""
    if not session.get("real_session_active"):
        return False
    if str(session.get("entry_submit_status") or "") != "ORDER_CONFIRMED":
        return False
    if str(session.get("entry_terminal_outcome") or "") != FLAT_OUTCOME:
        return False
    session.pop("entry_terminal_outcome", None)
    session.pop("entry_terminal_reconciled_at", None)
    session.pop("entry_terminal_reconcile_required", None)
    return True


def _session_trade_generation(session: dict[str, Any]) -> int:
    try:
        return int(session.get("trade_generation") or 0)
    except (TypeError, ValueError):
        return 0


def _authority_evidence_present(pa: dict[str, Any] | None) -> bool:
    if not pa:
        return False
    if pa.get("evidence"):
        return True
    for key in ("long_state", "short_state", "last_confirmed_long_qty", "last_confirmed_short_qty"):
        if pa.get(key) not in (None, ""):
            return True
    return False


def assess_owned_orders_flat_block(session: dict[str, Any]) -> dict[str, Any]:
    """Owned non-terminal exchange orders block flat retirement."""
    sym = str(session.get("symbol") or "").upper()
    blocking: list[dict[str, Any]] = []
    omap = dict(session.get("order_map") or {})
    oa_by_id = dict((session.get("order_authority") or {}).get("by_order_id") or {})
    checked: set[str] = set()
    for ref, mapped in omap.items():
        if not isinstance(mapped, dict):
            continue
        oid = str(mapped.get("order_id") or "").strip()
        if not oid or oid in checked:
            continue
        checked.add(oid)
        obs = get_order_observation(symbol=sym, order_id=oid)
        lc = observation_lifecycle_evidence(obs) if obs else dict(oa_by_id.get(oid) or {})
        status = str(lc.get("order_status") or mapped.get("exchange_status") or "")
        if status and status in _ACTIVE_ORDER_STATUSES:
            blocking.append({"order_id": oid, "live_line_ref": ref, "order_status": status})
        elif status and not lc.get("is_terminal") and status not in ("", "Filled"):
            blocking.append({"order_id": oid, "live_line_ref": ref, "order_status": status, "reason": "non_terminal"})
    lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
    hoid = str(lc.get("hedge_order_id") or "").strip()
    if hoid and hoid not in checked:
        obs = get_order_observation(symbol=sym, order_id=hoid)
        if obs:
            hlc = observation_lifecycle_evidence(obs)
            if not hlc.get("is_terminal") and hlc.get("is_untriggered"):
                blocking.append({"order_id": hoid, "live_line_ref": "hedge_lifecycle", "order_status": hlc.get("order_status")})
    return {"ok": not blocking, "blocking_orders": blocking}


def _leg_authority_blocks_flat(
    *,
    leg: str,
    pa: dict[str, Any],
    snap_qty: float | int | None,
) -> dict[str, Any] | None:
    state = str(pa.get(f"{leg}_state") or "")
    current = _qty_decimal(pa.get(f"current_{leg}_qty"))
    last = _qty_decimal(pa.get(f"last_confirmed_{leg}_qty"))
    snap = _qty_decimal(snap_qty)
    if state == CONFIRMED_ACTIVE or (current is not None and current > 0):
        return {
            "ok": False,
            "blocked": True,
            "reason": f"position_authority_{leg}_active",
            f"{leg}_qty": format(current or last or Decimal("0"), "f"),
            "authority_state": state,
        }
    if state == CONFLICTING:
        return {"ok": False, "blocked": True, "reason": f"position_authority_{leg}_conflicting"}
    if snap is not None and snap <= 0 and last is not None and last > 0:
        if state not in (CONFIRMED_FLAT, "") and state not in (UNKNOWN, STALE, READ_FAILED):
            return {"ok": False, "blocked": True, "reason": "stale_flat_snapshot_conflicts_with_authority", "leg": leg}
        if state in (STALE, UNKNOWN, READ_FAILED):
            return {
                "ok": False,
                "blocked": True,
                "reason": f"position_authority_{leg}_unresolved_after_active",
                "last_confirmed_qty": format(last, "f"),
            }
    if state in (UNKNOWN, READ_FAILED) and (current is None or current < 0) and (snap is None or snap < 0):
        return {"ok": False, "blocked": True, "reason": f"position_authority_{leg}_unknown"}
    return None


_ACCOUNTING_ONLY_CONFLICTS = frozenset({"accounting_long_mismatch", "accounting_short_mismatch"})


def _conflicts_are_stale_accounting_only(conflicts: list[str]) -> bool:
    if not conflicts:
        return False
    return all(str(c) in _ACCOUNTING_ONLY_CONFLICTS for c in conflicts)


def _symbol_exchange_positions_physically_flat(exchange_snapshot: dict[str, Any]) -> bool:
    """Exchange position list proves symbol flat (independent of ledger residual)."""
    if not exchange_snapshot.get("ok"):
        return False
    if exchange_snapshot.get("positions_ok") is False or exchange_snapshot.get("open_orders_ok") is False:
        return False
    if exchange_snapshot.get("long_qty") is None or exchange_snapshot.get("short_qty") is None:
        return False
    long_q = Decimal(str(exchange_snapshot.get("long_qty") or "0"))
    short_q = Decimal(str(exchange_snapshot.get("short_qty") or "0"))
    return long_q <= 0 and short_q <= 0


def _position_authority_exchange_flat_aligned(
    pa: dict[str, Any] | None,
    exchange_snapshot: dict[str, Any],
) -> bool:
    """PA does not assert an open leg while exchange positions are flat."""
    if not _symbol_exchange_positions_physically_flat(exchange_snapshot):
        return False
    if not pa:
        return False
    for leg in ("long", "short"):
        block = _leg_authority_blocks_flat(
            leg=leg,
            pa=pa,
            snap_qty=exchange_snapshot.get(f"{leg}_qty"),
        )
        if block:
            return False
    return True


def _ledger_residual_only_deficits(remaining_deficits: list[dict[str, Any]]) -> bool:
    if not remaining_deficits:
        return False
    return all(str(d.get("reason") or "") == "ledger_residual_qty" for d in remaining_deficits)


def _archive_historical_ledger_residual_before_release(
    session: dict[str, Any],
    *,
    exchange_snapshot: dict[str, Any],
    worker_accounting: dict[str, Any] | None,
    remaining_deficits: list[dict[str, Any]],
    worker_state: Any | None,
) -> None:
    """Preserve historical ledger residual; do not fabricate fills or P&L."""
    residual = worker_ledger_residual_qtys(worker_state) if worker_state is not None else {}
    archives = list(session.get("terminal_ledger_residual_records") or [])
    archives.append(
        {
            "archived_at": _utc_stamp(),
            "trade_generation": session.get("trade_generation"),
            "exchange_snapshot": {
                "long_qty": exchange_snapshot.get("long_qty"),
                "short_qty": exchange_snapshot.get("short_qty"),
                "open_orders_total": exchange_snapshot.get("open_orders_total"),
                "positions_ok": exchange_snapshot.get("positions_ok"),
                "open_orders_ok": exchange_snapshot.get("open_orders_ok"),
            },
            "worker_accounting_at_release": dict(worker_accounting or {}),
            "ledger_residual_qtys": residual,
            "remaining_deficits": list(remaining_deficits),
        }
    )
    session["terminal_ledger_residual_records"] = archives[-20:]
    session["historical_accounting_incomplete"] = True
    session["exchange_flat_ledger_residual_archived"] = True


def _authoritative_exchange_flat_evidence(
    exchange_snapshot: dict[str, Any],
    pa: dict[str, Any] | None,
) -> bool:
    """REST/bundled flat book with both PA legs CONFIRMED_FLAT (not qty-alone proof)."""
    if not exchange_snapshot.get("ok"):
        return False
    if exchange_snapshot.get("positions_ok") is False or exchange_snapshot.get("open_orders_ok") is False:
        return False
    if exchange_snapshot.get("long_qty") is None or exchange_snapshot.get("short_qty") is None:
        return False
    long_q = Decimal(str(exchange_snapshot.get("long_qty") or "0"))
    short_q = Decimal(str(exchange_snapshot.get("short_qty") or "0"))
    if long_q > 0 or short_q > 0:
        return False
    if not pa:
        return False
    if str(pa.get("long_state") or "") != CONFIRMED_FLAT:
        return False
    if str(pa.get("short_state") or "") != CONFIRMED_FLAT:
        return False
    return True


def stale_confirmed_snapshot_qtys(session: dict[str, Any]) -> tuple[Decimal, Decimal] | None:
    snap = session.get("confirmed_position_snapshot")
    if not isinstance(snap, dict):
        return None
    return (
        Decimal(str(snap.get("long_qty") or "0")),
        Decimal(str(snap.get("short_qty") or "0")),
    )


def needs_stale_flat_reconciled_snapshot_cleanup(
    session: dict[str, Any],
    *,
    exchange_snapshot: dict[str, Any],
) -> bool:
    """TG5-class: flat-reconciled label with non-zero confirmed snapshot while exchange is flat."""
    if str(session.get("entry_submit_status") or "") != FLAT_RECONCILE_STATUS:
        return False
    stale = stale_confirmed_snapshot_qtys(session)
    if stale is None or (stale[0] <= 0 and stale[1] <= 0):
        return False
    if not exchange_snapshot.get("ok"):
        return False
    ex_long = Decimal(str(exchange_snapshot.get("long_qty") or "0"))
    ex_short = Decimal(str(exchange_snapshot.get("short_qty") or "0"))
    return ex_long <= 0 and ex_short <= 0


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
    position_authority: dict[str, Any] | None = None,
    worker_accounting: dict[str, Any] | None = None,
    worker_state: Any | None = None,
) -> dict[str, Any]:
    """Fail-closed flat release — REST snapshot plus Position/Order authority (direction-neutral)."""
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
    if exchange_snapshot.get("positions_ok") is False or exchange_snapshot.get("open_orders_ok") is False:
        return {"ok": False, "blocked": True, "reason": "incomplete_exchange_bundle"}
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

    sym = str(session.get("symbol") or exchange_snapshot.get("symbol") or "").upper()
    live_sid = str(session.get("live_setup_id") or "")
    pa = position_authority or _resolve_position_authority(session, symbol=sym, live_setup_id=live_sid)
    if _authority_evidence_present(pa):
        assert pa is not None
        for leg, snap_q in (("long", exchange_snapshot.get("long_qty")), ("short", exchange_snapshot.get("short_qty"))):
            block = _leg_authority_blocks_flat(leg=leg, pa=pa, snap_qty=snap_q)
            if block:
                block["position_authority"] = {
                    "long_state": pa.get("long_state"),
                    "short_state": pa.get("short_state"),
                    "current_long_qty": pa.get("current_long_qty"),
                    "current_short_qty": pa.get("current_short_qty"),
                    "conflicts": pa.get("conflicts"),
                }
                return block
        conflicts = list(pa.get("conflicts") or [])
        if conflicts and long_q <= 0 and short_q <= 0:
            defer_accounting = _authoritative_exchange_flat_evidence(exchange_snapshot, pa) and _conflicts_are_stale_accounting_only(
                conflicts
            )
            if not defer_accounting:
                return {
                    "ok": False,
                    "blocked": True,
                    "reason": "position_authority_conflict",
                    "conflicts": conflicts,
                }

    acct_long = _qty_decimal((worker_accounting or {}).get("long_qty"))
    acct_short = _qty_decimal((worker_accounting or {}).get("short_qty"))
    if acct_long is not None or acct_short is not None:
        al = acct_long if acct_long is not None else Decimal("0")
        ash = acct_short if acct_short is not None else Decimal("0")
        if (al > 0 or ash > 0) and long_q <= 0 and short_q <= 0:
            pa_for_flat = pa if _authority_evidence_present(pa) else None
            if not (
                _authoritative_exchange_flat_evidence(exchange_snapshot, pa_for_flat)
                or _position_authority_exchange_flat_aligned(pa_for_flat, exchange_snapshot)
            ):
                return {
                    "ok": False,
                    "blocked": True,
                    "reason": "worker_ledger_not_flat",
                    "ledger_long_qty": format(al, "f"),
                    "ledger_short_qty": format(ash, "f"),
                }
        if (long_q > 0 or short_q > 0) and al <= 0 and ash <= 0:
            return {
                "ok": False,
                "blocked": True,
                "reason": "accounting_exposure_conflict",
                "exchange_long_qty": format(long_q, "f"),
                "exchange_short_qty": format(short_q, "f"),
            }

    owned_orders = assess_owned_orders_flat_block(session)
    if not owned_orders.get("ok"):
        open_total = int(exchange_snapshot.get("open_orders_total") or 0)
        entry_open = int(exchange_snapshot.get("entry_open_matches") or 0)
        if open_total <= 0 and entry_open <= 0:
            return {
                "ok": False,
                "blocked": True,
                "reason": "owned_non_terminal_orders",
                **owned_orders,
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
    out: dict[str, Any] = {"ok": True, "blocked": False, "reason": "flat_confirmed"}
    if worker_state is not None:
        deficits = accounting_deficits_for_session(session, worker_state, symbol=sym)
        if deficits:
            out["accounting_incomplete_at_release"] = True
            out["accounting_deficits"] = deficits
    return out


# Observability wrap: preserve the canonical eligibility implementation.
_assess_flat_release_eligibility_canonical = assess_flat_release_eligibility


def assess_flat_release_eligibility(  # type: ignore[no-redef]
    *,
    session: dict[str, Any],
    exchange_snapshot: dict[str, Any],
    position_authority: dict[str, Any] | None = None,
    worker_accounting: dict[str, Any] | None = None,
    worker_state: Any | None = None,
) -> dict[str, Any]:
    sym = str(session.get("symbol") or exchange_snapshot.get("symbol") or "").upper()
    live_sid = str(session.get("live_setup_id") or "")
    resolved_pa = position_authority
    if resolved_pa is None:
        resolved_pa = _resolve_position_authority(session, symbol=sym, live_setup_id=live_sid)
    out = _assess_flat_release_eligibility_canonical(
        session=session,
        exchange_snapshot=exchange_snapshot,
        position_authority=resolved_pa,
        worker_accounting=worker_accounting,
        worker_state=worker_state,
    )
    try:
        emit_flat_reconcile_decision(
            session=session,
            exchange_snapshot=exchange_snapshot,
            position_authority=resolved_pa,
            worker_accounting=worker_accounting,
            result=out,
        )
    except Exception:
        pass
    return out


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
        if ref != _live_entry_ref():
            omap.pop(ref, None)
    session["order_map"] = omap


def _safe_get_workspace() -> Any | None:
    try:
        return get_workspace()
    except Exception:
        return None


def _archive_close_rest_preview_lines(preview: dict[str, Any]) -> bool:
    """Remove automatic Close Rest from preview (not part of the four-line strategy template)."""
    kept: list[dict[str, Any]] = []
    archived: list[dict[str, Any]] = list(preview.get("archived_action_lines") or [])
    changed = False
    for raw in list(preview.get("action_lines") or []):
        if not isinstance(raw, dict):
            continue
        if str(raw.get("hedge_action") or "") != "hedge_close_rest":
            kept.append(raw)
            continue
        tagged = dict(raw)
        tagged["pre_start_archived_at"] = _utc_stamp()
        tagged["pre_start_archive_reason"] = "post_trade_close_rest_retired"
        archived.append(tagged)
        changed = True
    if not changed:
        return False
    preview["action_lines"] = kept
    preview["archived_action_lines"] = archived[-40:]
    preview["revision"] = int(preview.get("revision") or 0) + 1
    preview["exchange_writes"] = 0
    preview.pop("close_rest_auto_v1", None)
    strat = dict(preview.get("strategy") or {})
    for key in ("close_rest_trigger_price", "close_rest_auto_trigger", "automatic_close_rest_price"):
        strat.pop(key, None)
    if strat:
        preview["strategy"] = strat
    return True


def _archive_terminal_dynamic_exit_session_state(session: dict[str, Any]) -> None:
    """Archive confirmed exit bindings, then clear obsolete dynamic exit fields (records preserved)."""
    legs = dict(session.get("exit_legs") or {})
    overrides = dict(session.get("manual_exit_overrides") or {})
    if legs or overrides or session.get("applied_exit_revision") or session.get("dynamic_exits_armed"):
        archives = list(session.get("terminal_exit_leg_records") or [])
        archives.append(
            {
                "archived_at": _utc_stamp(),
                "outcome": FLAT_OUTCOME,
                "trade_generation": session.get("trade_generation"),
                "exit_legs": legs,
                "manual_exit_overrides": overrides,
                "applied_exit_revision": session.get("applied_exit_revision"),
                "dynamic_exits_armed": bool(session.get("dynamic_exits_armed")),
                "setup_completed": session.get("setup_completed"),
            }
        )
        session["terminal_exit_leg_records"] = archives[-20:]
    session.pop("exit_legs", None)
    session.pop("manual_exit_overrides", None)
    session.pop("manual_exit_override_meta", None)
    session.pop("applied_exit_revision", None)
    session["dynamic_exits_armed"] = False
    session["setup_completed"] = False
    session.pop("hlm_exit_reconciliation_active", None)
    session.pop("opening_writes_blocked", None)


def _rebind_strategy_preview_after_flat_release(
    workspace: Any,
    preview: dict[str, Any],
    session: dict[str, Any],
) -> None:
    """Align preview action_lines with chart-backed strategy template after flat retirement."""
    if str(session.get("entry_submit_status") or "") != FLAT_RECONCILE_STATUS:
        return
    if session.get("real_session_active") or pending_entry_session_active(session):
        return
    _archive_close_rest_preview_lines(preview)
    sym = str(preview.get("symbol") or session.get("symbol") or "").upper()
    try:
        from research_charts.hlm_live_preview_sync_v1 import build_action_lines_from_chart
        from research_charts.hlm_live_real_start_state_v1 import archive_obsolete_pre_start_action_lines
    except ImportError:
        return
    canon = [
        ln
        for ln in (build_action_lines_from_chart(workspace, symbol=sym, existing_preview=preview) or [])
        if str(ln.get("hedge_action") or "") != "hedge_close_rest"
    ]
    if canon:
        archive_obsolete_pre_start_action_lines(preview, session_doc=session, canonical_lines=canon)


def _archive_obsolete_preview_lines_after_confirmed_flat(
    preview: dict[str, Any],
    session: dict[str, Any],
) -> None:
    """After flat terminal release only: drop Close Rest; keep chart-backed plan lines."""
    if str(session.get("entry_submit_status") or "") != FLAT_RECONCILE_STATUS:
        return
    if session.get("real_session_active") or session.get("pending_entry_session_active"):
        return
    if preview.get("real_session_active") or preview.get("pending_entry_session_active"):
        return

    _archive_close_rest_preview_lines(preview)

    sym = str(preview.get("symbol") or session.get("symbol") or "").upper()
    ws = _safe_get_workspace()
    canon: list[dict[str, Any]] = []
    if ws is not None:
        try:
            from research_charts.hlm_live_preview_sync_v1 import build_action_lines_from_chart

            canon = [
                ln
                for ln in (build_action_lines_from_chart(ws, symbol=sym, existing_preview=preview) or [])
                if str(ln.get("hedge_action") or "") != "hedge_close_rest"
            ]
        except Exception:
            canon = []
    try:
        from research_charts.hlm_live_real_start_state_v1 import archive_obsolete_pre_start_action_lines
    except ImportError:
        return
    if canon:
        archive_obsolete_pre_start_action_lines(preview, session_doc=session, canonical_lines=canon)
        return

    close_rest_ref = "close_rest_auto_v1"
    kept: list[dict[str, Any]] = []
    archived: list[dict[str, Any]] = list(preview.get("archived_action_lines") or [])
    changed = False
    for raw in list(preview.get("action_lines") or []):
        if not isinstance(raw, dict):
            continue
        ref = str(raw.get("live_line_ref") or "")
        sid = str(raw.get("sim_drawing_id") or "").strip()
        if (
            ref == close_rest_ref
            and not sid
            and str(raw.get("hedge_action") or "") == "hedge_close_rest"
        ):
            tagged = dict(raw)
            tagged["pre_start_archived_at"] = _utc_stamp()
            tagged["pre_start_archive_reason"] = "orphan_automatic_close_rest_no_chart_binding"
            archived.append(tagged)
            changed = True
            continue
        kept.append(raw)
    if not changed:
        return
    preview["action_lines"] = kept
    preview["archived_action_lines"] = archived[-40:]
    preview["revision"] = int(preview.get("revision") or 0) + 1
    preview["exchange_writes"] = 0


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
    omap.pop(_live_entry_ref(), None)
    session["order_map"] = omap
    clear_obsolete_real_entry_fill_fields(session)
    session.pop("emergency_lock", None)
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
            line["exchange_status"] = execution_status_draft()
        _archive_obsolete_preview_lines_after_confirmed_flat(preview, session)
    _archive_terminal_dynamic_exit_session_state(session)
    try:
        apply_central_state_snapshot_dual_write(session)
    except Exception:
        pass
    session.pop("confirmed_position_snapshot", None)
    session.pop("execution_accounting_pending", None)
    session.pop("execution_accounting_recovery_recommended", None)
    session.pop("accounting_position_discrepancy", None)
    session.pop("exchange_flat_accounting_incomplete", None)
    try:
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
        root = resolve_real_exec_dir()
        os.environ.setdefault("HLM_LIVE_REAL_EXEC_DATA_DIR", str(root))
        write_guard_symbol(symbol=symbol.upper(), setup_id=live_setup_id.replace("-live", ""), live_armed=False)
    except Exception:
        pass


def _readonly_history_order_manager(executor: Any | None) -> Any:
    """GET /v5/order/history only — does not pass REAL write gate."""
    om = resolve_order_manager_for_accounting_recovery(executor)
    if om is not None:
        return om
    try:
        return load_canonical_order_manager(require_credentials=True)
    except Exception:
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


def _cancel_owned_setup_orders_before_flat_release(
    *,
    executor: Any,
    session: dict[str, Any],
    symbol: str,
    live_setup_id: str,
) -> dict[str, Any]:
    from hlm.reconciliation.reconciliation_runtime_ports import reconciliation_runtime_ports

    fn = reconciliation_runtime_ports().extras.get("cancel_all_setup_orders_real")
    if not callable(fn):
        return {"ok": False, "skipped": "cancel_port_missing", "actual_exchange_writes": 0}
    setup_id = str(live_setup_id or "").replace("-live", "")
    return fn(executor, symbol=symbol.upper(), setup_id=setup_id, live_setup_id=live_setup_id)


def _worker_accounting_dict(worker_state: Any | None) -> dict[str, Any] | None:
    if worker_state is None:
        return None
    acct = getattr(worker_state, "accounting", None)
    if acct is None:
        return {"long_qty": "0", "short_qty": "0"}
    return {
        "long_qty": format(getattr(acct, "long_qty", Decimal("0")), "f"),
        "short_qty": format(getattr(acct, "short_qty", Decimal("0")), "f"),
    }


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
    worker_state: Any | None = None,
    worker_accounting: dict[str, Any] | None = None,
) -> dict[str, Any]:

    sym = symbol.upper()
    out: dict[str, Any] = {"ok": True, "actual_exchange_writes": 0, "symbol": sym, "live_setup_id": live_setup_id}
    decision_trade_generation = int(session.get("trade_generation") or 1)
    acct = worker_accounting or _worker_accounting_dict(worker_state)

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
    if positions_bundle is None and isinstance(snap, dict):
        positions_bundle = snap.get("positions_bundle")
    if open_orders_bundle is None and isinstance(snap, dict):
        open_orders_bundle = snap.get("open_orders_bundle")
    out["exchange_snapshot"] = snap
    pa = _ingest_position_authority_from_bundles(
        session,
        symbol=sym,
        live_setup_id=live_setup_id,
        positions_bundle=positions_bundle,
        worker_accounting=acct,
    )
    elig = assess_flat_release_eligibility(
        session=session,
        exchange_snapshot=snap,
        position_authority=pa,
        worker_accounting=acct,
    )
    if not elig.get("ok") and elig.get("reason") == "open_orders_remain":
        long_q = Decimal(str(snap.get("long_qty") or "0"))
        short_q = Decimal(str(snap.get("short_qty") or "0"))
        if (
            executor is not None
            and long_q <= 0
            and short_q <= 0
            and _authoritative_exchange_flat_evidence(snap, pa)
        ):
            cancel_out = _cancel_owned_setup_orders_before_flat_release(
                executor=executor,
                session=session,
                symbol=sym,
                live_setup_id=live_setup_id,
            )
            out["owned_order_cancel"] = cancel_out
            out["actual_exchange_writes"] = int(out.get("actual_exchange_writes") or 0) + int(
                cancel_out.get("actual_exchange_writes") or 0
            )
            if cancel_out.get("ok"):
                snap = prefetch_exchange_snapshot(sym, live_setup_id, session)
                out["exchange_snapshot"] = snap
                elig = assess_flat_release_eligibility(
                    session=session,
                    exchange_snapshot=snap,
                    position_authority=pa,
                    worker_accounting=acct,
                )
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
    if int(session.get("trade_generation") or 1) != decision_trade_generation:
        return {
            "ok": False,
            "blocked": True,
            "reason": "trade_generation_changed_before_release",
            "expected": decision_trade_generation,
            "actual": session.get("trade_generation"),
        }
    elig_final = assess_flat_release_eligibility(
        session=session,
        exchange_snapshot=snap,
        position_authority=pa or _resolve_position_authority(session, symbol=sym, live_setup_id=live_setup_id),
        worker_accounting=acct,
        worker_state=worker_state,
    )
    if not elig_final.get("ok"):
        out["ok"] = False
        out["blocked"] = True
        out["reason"] = elig_final.get("reason")
        out["atomic_revalidation"] = elig_final
        return out

    remaining_deficits: list[dict[str, Any]] = []
    if worker_state is not None:
        engine_cls = hlm_worker_engine_type()
        engine_cls._require_full = True
        engine = engine_cls()
        engine.ensure_setup(sym, live_setup_id.replace("-live", ""))
        if worker_state.recorded_trade_generation is None:
            worker_state.recorded_trade_generation = decision_trade_generation
        if executor is not None:
            try_recover_session_accounting_deficits(
                engine,
                worker_state,
                session,
                symbol=sym,
                executor=executor,
            )
            recover_attributed_external_position_closures(
                engine,
                worker_state,
                session,
                symbol=sym,
                executor=executor,
            )
        remaining_deficits = accounting_deficits_for_session(session, worker_state, symbol=sym)
        long_ex = Decimal(str(snap.get("long_qty") or "0"))
        short_ex = Decimal(str(snap.get("short_qty") or "0"))
        if long_ex <= 0 and short_ex <= 0:
            residual = worker_ledger_residual_qtys(worker_state)
            long_r = Decimal(str(residual.get("long_qty") or "0"))
            short_r = Decimal(str(residual.get("short_qty") or "0"))
            if long_r > 0 or short_r > 0:
                remaining_deficits = list(remaining_deficits)
                remaining_deficits.append(
                    {
                        "reason": "ledger_residual_qty",
                        "ledger_long_qty": residual.get("long_qty"),
                        "ledger_short_qty": residual.get("short_qty"),
                    }
                )
        refreshed = _worker_accounting_dict(worker_state)
        if refreshed is not None:
            acct = refreshed
        if remaining_deficits:
            symbol_flat_ledger_residual_only = (
                _position_authority_exchange_flat_aligned(pa, snap)
                and _ledger_residual_only_deficits(remaining_deficits)
            )
            if symbol_flat_ledger_residual_only:
                _archive_historical_ledger_residual_before_release(
                    session,
                    exchange_snapshot=snap,
                    worker_accounting=acct,
                    remaining_deficits=remaining_deficits,
                    worker_state=worker_state,
                )
                out["mode"] = "symbol_based_flat_release_with_ledger_residual_archived"
                out["remaining_deficits_archived"] = list(remaining_deficits)
            else:
                apply_exchange_flat_accounting_pending(
                    session,
                    preview=preview,
                    mapping=mapping,
                    meta=meta,
                    exchange_snapshot=snap,
                    worker_accounting=acct,
                    remaining_deficits=remaining_deficits,
                )
                _maybe_release_symbol_guard(session, symbol=sym, live_setup_id=live_setup_id)
                tmp = path.with_suffix(path.suffix + ".tmp")
                tmp.write_text(json.dumps(session, indent=2), encoding="utf-8")
                os.replace(tmp, path)
                if preview is not None and preview_root is not None and persist_preview:
                    save_preview(preview, root=preview_root)
                save_real_session(session, root=root)
                append_audit_event(
                    symbol=sym,
                    live_setup_id=live_setup_id,
                    event_type="entry_position_flat_accounting_recovery_pending",
                    payload={
                        "operator": operator,
                        "outcome": FLAT_OUTCOME,
                        "trade_generation": decision_trade_generation,
                        "remaining_deficits": remaining_deficits,
                        "exchange_snapshot": snap,
                        "actual_exchange_writes": 0,
                    },
                )
                out["released"] = True
                out["accounting_recovery_pending"] = True
                out["entry_submit_status"] = flat_accounting_recovery_pending_status()
                out["remaining_deficits"] = remaining_deficits
                return out

    _apply_flat_session_release(
        session,
        preview=preview,
        mapping=mapping,
        meta=meta,
        exchange_snapshot=snap,
    )
    if preview is not None and workspace is not None:
        _rebind_strategy_preview_after_flat_release(workspace, preview, session)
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


def recover_historical_session_retirement_operator(
    *,
    symbol: str,
    live_setup_id: str,
    operator: str,
    reason: str,
    exchange_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Disarmed historical retirement: owned + attributed external recovery, then controlled archival."""

    sym = symbol.upper()
    root = resolve_real_exec_dir()
    session = load_real_session(sym, live_setup_id, root=root) or {}
    snap = exchange_snapshot or build_flat_reconcile_snapshot(symbol=sym, live_setup_id=live_setup_id, session=session)
    prow = resolve_live_preview_dir()
    preview = load_preview(sym, live_setup_id, root=prow)
    from hlm.execution.real_executor import HlmLiveRealExecutor

    out = reconcile_historical_session_retirement(
        symbol=sym,
        live_setup_id=live_setup_id,
        session=session,
        executor=HlmLiveRealExecutor(),
        preview=preview,
        preview_root=prow,
        persist_preview=True,
        exec_root=root,
        operator=operator,
        exchange_snapshot=snap,
    )
    out["recovery_reason"] = reason
    return out


def _prepare_flat_reconcile_worker_state(
    *,
    symbol: str,
    live_setup_id: str,
    session: dict[str, Any],
) -> tuple[Any | None, dict[str, Any] | None]:
    """Load persisted worker ledger; block on session vs worker trade_generation mismatch."""
    sym = symbol.upper()
    session_tg = int(session.get("trade_generation") or 1)
    engine_cls = hlm_worker_engine_type()
    engine_cls._require_full = True
    engine = engine_cls()
    base = live_setup_id.replace("-live", "")
    worker_state = engine.ensure_setup(sym, base)
    load_fills = getattr(engine, "_load_fills", None)
    if callable(load_fills):
        load_fills(worker_state)
    recorded = worker_state.recorded_trade_generation
    if recorded is not None and int(recorded) != session_tg:
        return None, {
            "ok": False,
            "blocked": True,
            "reason": "worker_session_trade_generation_mismatch",
            "session_trade_generation": session_tg,
            "worker_recorded_trade_generation": int(recorded),
        }
    if recorded is None:
        worker_state.recorded_trade_generation = session_tg
    return worker_state, None


def recover_flat_real_session_operator(
    *,
    symbol: str,
    live_setup_id: str,
    operator: str,
    reason: str,
    exchange_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One-shot operator recovery (session files + guard only)."""
    from hlm.execution.real_executor import HlmLiveRealExecutor

    sym = symbol.upper()
    root = resolve_real_exec_dir()
    session = load_real_session(sym, live_setup_id, root=root) or {}
    snap = exchange_snapshot or build_flat_reconcile_snapshot(symbol=sym, live_setup_id=live_setup_id, session=session)
    prow = resolve_live_preview_dir()
    preview = load_preview(sym, live_setup_id, root=prow)

    worker_state, worker_block = _prepare_flat_reconcile_worker_state(
        symbol=sym,
        live_setup_id=live_setup_id,
        session=session,
    )
    if worker_block is not None:
        worker_block["recovery_reason"] = reason
        return worker_block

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
        worker_state=worker_state,
    )
    out["recovery_reason"] = reason
    return out


def maybe_flat_reconcile_at_worker_tick(
    *,
    symbol: str,
    live_setup_id: str,
    executor: Any,
    accounting_long: Decimal | int | float | None = None,
    accounting_short: Decimal | int | float | None = None,
    session_doc: dict[str, Any] | None = None,
    worker_state: Any | None = None,
    positions_bundle: dict[str, Any] | None = None,
    open_orders_bundle: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Worker hook after authority/accounting refresh — never infer flat from default zero ledger."""

    sym = symbol.upper()
    root = resolve_real_exec_dir()
    session = dict(session_doc or load_real_session(sym, live_setup_id, root=root) or {})
    if not needs_flat_position_lifecycle_reconcile(session):
        return None
    acct = _worker_accounting_dict(worker_state)
    if acct is None:
        try:
            al = Decimal(str(accounting_long if accounting_long is not None else "0"))
            ash = Decimal(str(accounting_short if accounting_short is not None else "0"))
            acct = {"long_qty": format(al, "f"), "short_qty": format(ash, "f")}
        except Exception:
            acct = None
    preview = load_preview(sym, live_setup_id, root=resolve_live_preview_dir())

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
        worker_state=worker_state,
        worker_accounting=acct,
        positions_bundle=positions_bundle,
        open_orders_bundle=open_orders_bundle,
    )

__all__ = [
    "FLAT_OUTCOME",
    "FLAT_RECONCILE_STATUS",
    "_resolve_position_authority",
    "assess_flat_release_eligibility",
    "assess_owned_orders_flat_block",
    "build_flat_reconcile_snapshot",
    "can_skip_flat_reconcile_on_priority_confirmed_long",
    "maybe_flat_reconcile_at_worker_tick",
    "needs_flat_position_lifecycle_reconcile",
    "needs_stale_flat_reconciled_snapshot_cleanup",
    "reconcile_flat_position_lifecycle_session",
    "recover_flat_real_session_operator",
    "recover_historical_session_retirement_operator",
    "sanitize_obsolete_terminal_metadata_on_active_entry",
    "_apply_flat_session_release",
    "_entry_row",
    "_readonly_history_order_manager",
    "_session_backup_path",
    "_terminalize_hedge_lifecycle_on_flat",
    "_utc_stamp",
    "positions_bundle_from_exchange_quantities",
    "reconcile_position_authority_for_clean_start_gate",
]
