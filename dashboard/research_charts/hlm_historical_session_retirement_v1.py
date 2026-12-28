"""Controlled historical session retirement after exchange-flat closure (disarmed)."""

from __future__ import annotations

import json
import os
import shutil
from decimal import Decimal
from pathlib import Path
from typing import Any

from .hlm_flat_accounting_recovery_v1 import (
    FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS,
    accounting_deficits_for_session,
    session_accounting_recovery_pending,
    try_recover_session_accounting_deficits,
)
from .hlm_live_flat_position_reconcile_v1 import (
    FLAT_OUTCOME,
    FLAT_RECONCILE_STATUS,
    _apply_flat_session_release,
    _entry_row,
    _session_backup_path,
    _utc_stamp,
    assess_flat_release_eligibility,
    build_flat_reconcile_snapshot,
    needs_flat_position_lifecycle_reconcile,
)
from .hlm_worker_external_position_closure_v1 import (
    SESSION_APPLIED_KEY,
    SESSION_UNRESOLVED_KEY,
    recover_attributed_external_position_closures,
    worker_ledger_residual_qtys,
)

HISTORICAL_INCOMPLETE_ACCOUNTING_STATUS = "HISTORICAL_SESSION_RETIRED_INCOMPLETE_ACCOUNTING"
OPERATOR_AUTH_KEY = "operator_historical_retirement_authorization"


def operator_historical_retirement_authorized(session: dict[str, Any]) -> dict[str, Any] | None:
    auth = session.get(OPERATOR_AUTH_KEY)
    if not isinstance(auth, dict):
        return None
    tg = int(session.get("trade_generation") or 0)
    if int(auth.get("trade_generation") or 0) != tg:
        return None
    if not auth.get("acknowledge_incomplete_accounting"):
        return None
    if not str(auth.get("operator") or "").strip():
        return None
    return auth


def physical_retirement_prerequisites(
    *,
    session: dict[str, Any],
    exchange_snapshot: dict[str, Any],
    position_authority: dict[str, Any] | None,
    worker_accounting: dict[str, Any] | None,
) -> dict[str, Any]:
    """Exchange-flat and safety gates without requiring a flat worker ledger."""
    if session.get("entry_submit_inflight"):
        return {"ok": False, "blocked": True, "reason": "entry_submit_inflight"}
    if session.get("entry_amend_inflight"):
        return {"ok": False, "blocked": True, "reason": "entry_amend_inflight"}
    if not exchange_snapshot.get("ok"):
        return {"ok": False, "blocked": True, "reason": "incomplete_exchange_snapshot"}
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
        }
    elig = assess_flat_release_eligibility(
        session=session,
        exchange_snapshot=exchange_snapshot,
        position_authority=position_authority,
        worker_accounting=worker_accounting,
    )
    acct_long = Decimal(str((worker_accounting or {}).get("long_qty") or "0"))
    acct_short = Decimal(str((worker_accounting or {}).get("short_qty") or "0"))
    ledger_flat = acct_long <= 0 and acct_short <= 0
    if elig.get("reason") == "worker_ledger_not_flat":
        return {"ok": True, "blocked": False, "reason": "physical_flat_ledger_gap", "ledger_gate": elig}
    if elig.get("ok") and not ledger_flat and long_q <= 0 and short_q <= 0:
        return {
            "ok": True,
            "blocked": False,
            "reason": "physical_flat_ledger_gap",
            "ledger_gate": elig,
            "ledger_residual": {"long_qty": format(acct_long, "f"), "short_qty": format(acct_short, "f")},
        }
    if not elig.get("ok"):
        return {"ok": False, "blocked": True, "reason": elig.get("reason"), "eligibility": elig}
    return {"ok": True, "blocked": False, "reason": "fully_eligible", "eligibility": elig}


def export_worker_archive(engine: Any, worker_state: Any) -> dict[str, Any]:
    fills_out = []
    for f in worker_state.fills or []:
        if hasattr(f, "to_dict"):
            fills_out.append(f.to_dict())
    dedupe_ids = []
    try:
        dedupe_ids = sorted(worker_state.dedupe_store()._seen)
    except Exception:
        pass
    return {
        "trade_generation": worker_state.recorded_trade_generation,
        "accounting": worker_state.accounting.to_dict() if worker_state.accounting else None,
        "fills": fills_out,
        "dedupe_exec_ids": dedupe_ids,
        "quarantine": list(getattr(worker_state, "quarantine", None) or []),
    }


def archive_historical_trade_with_worker_evidence(
    session: dict[str, Any],
    *,
    symbol: str,
    live_setup_id: str,
    preview: dict[str, Any] | None,
    worker_archive: dict[str, Any],
    incomplete_accounting: bool,
) -> Path:
    from .hlm_live_real_clean_start_v1 import archive_trade_execution_state

    path = archive_trade_execution_state(session, symbol=symbol, live_setup_id=live_setup_id, preview=preview)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        raw["historical_accounting_incomplete"] = bool(incomplete_accounting)
        raw["worker_trade_archive"] = worker_archive
        raw["attributed_external_closure_applied"] = list(session.get(SESSION_APPLIED_KEY) or [])
        raw["unresolved_external_closure_evidence"] = list(session.get(SESSION_UNRESOLVED_KEY) or [])
        raw["accounting_position_discrepancy"] = dict(session.get("accounting_position_discrepancy") or {})
        path.write_text(json.dumps(raw, indent=2, default=str), encoding="utf-8")
    except Exception:
        pass
    return path


def assess_historical_session_retirement(
    *,
    session: dict[str, Any],
    exchange_snapshot: dict[str, Any],
    worker_state: Any,
    position_authority: dict[str, Any] | None = None,
) -> dict[str, Any]:
    acct = worker_ledger_residual_qtys(worker_state)
    physical = physical_retirement_prerequisites(
        session=session,
        exchange_snapshot=exchange_snapshot,
        position_authority=position_authority,
        worker_accounting=acct,
    )
    if not physical.get("ok"):
        return physical
    sym = str(session.get("symbol") or exchange_snapshot.get("symbol") or "").upper()
    owned_deficits = accounting_deficits_for_session(session, worker_state, symbol=sym)
    if owned_deficits:
        return {
            "ok": False,
            "blocked": True,
            "reason": "owned_accounting_deficits_remain",
            "owned_deficits": owned_deficits,
        }
    ledger_flat = (
        Decimal(acct.get("long_qty") or "0") <= 0 and Decimal(acct.get("short_qty") or "0") <= 0
    )
    auth = operator_historical_retirement_authorized(session)
    unresolved = list(session.get(SESSION_UNRESOLVED_KEY) or [])
    discrepancy = dict(session.get("accounting_position_discrepancy") or {})
    economic_complete = ledger_flat and not unresolved and not discrepancy.get("conflicts")
    if economic_complete and physical.get("reason") == "fully_eligible":
        return {"ok": True, "blocked": False, "mode": "canonical_flat_release", "ledger_flat": True}
    if ledger_flat and physical.get("reason") == "fully_eligible":
        return {
            "ok": True,
            "blocked": False,
            "mode": "flat_release_with_documented_gaps",
            "ledger_flat": True,
            "unresolved_external": unresolved,
            "accounting_discrepancy": discrepancy or None,
        }
    if auth and physical.get("reason") == "physical_flat_ledger_gap":
        return {
            "ok": True,
            "blocked": False,
            "mode": "operator_authorized_incomplete",
            "ledger_flat": False,
            "ledger_residual": acct,
            "operator": auth.get("operator"),
        }
    if physical.get("reason") == "physical_flat_ledger_gap":
        return {
            "ok": False,
            "blocked": True,
            "reason": "worker_ledger_not_flat",
            "ledger_residual": acct,
            "requires_operator_authorization": True,
        }
    return {"ok": False, "blocked": True, "reason": physical.get("reason") or "retirement_blocked"}


def reconcile_historical_session_retirement(
    *,
    symbol: str,
    live_setup_id: str,
    session: dict[str, Any],
    executor: Any | None = None,
    preview: dict[str, Any] | None = None,
    preview_root: Any = None,
    persist_preview: bool = False,
    exec_root: Path | None = None,
    operator: str = "hlm_historical_session_retirement",
    exchange_snapshot: dict[str, Any] | None = None,
    positions_bundle: dict[str, Any] | None = None,
    open_orders_bundle: dict[str, Any] | None = None,
    worker_state: Any | None = None,
) -> dict[str, Any]:
    """Disarmed: owned + attributed external recovery, then canonical or authorized incomplete retirement."""
    from .hlm_live_flat_position_reconcile_v1 import (
        _ingest_position_authority_from_bundles,
        _maybe_release_symbol_guard,
    )
    from .hlm_live_real_store_v1 import resolve_real_exec_dir, save_real_session
    from .hlm_live_store_v1 import save_preview
    from .hlm_worker_engine_v1 import HlmWorkerEngine

    sym = symbol.upper()
    out: dict[str, Any] = {"ok": True, "symbol": sym, "live_setup_id": live_setup_id, "actual_exchange_writes": 0}
    discrepancy_snapshot = dict(session.get("accounting_position_discrepancy") or {})
    decision_tg = int(session.get("trade_generation") or 1)
    if not (
        needs_flat_position_lifecycle_reconcile(session)
        or session_accounting_recovery_pending(session)
        or str(session.get("entry_submit_status") or "") == "ORDER_CONFIRMED"
    ):
        out["skipped"] = "no_historical_retirement_needed"
        return out

    snap = exchange_snapshot or build_flat_reconcile_snapshot(
        symbol=sym,
        live_setup_id=live_setup_id,
        session=session,
        positions_bundle=positions_bundle,
        open_orders_bundle=open_orders_bundle,
    )
    out["exchange_snapshot"] = snap
    pa = _ingest_position_authority_from_bundles(
        session,
        symbol=sym,
        live_setup_id=live_setup_id,
        positions_bundle=positions_bundle,
        worker_accounting=None,
    )
    if discrepancy_snapshot.get("conflicts"):
        session["accounting_position_discrepancy"] = discrepancy_snapshot
    base = live_setup_id.replace("-live", "")
    engine = HlmWorkerEngine()
    engine._require_full = True
    if worker_state is None:
        st = engine.ensure_setup(sym, base)
        st.recorded_trade_generation = decision_tg
        engine._load_fills(st)
    else:
        st = worker_state
        if st.recorded_trade_generation is None:
            st.recorded_trade_generation = decision_tg

    owned_before = accounting_deficits_for_session(session, st, symbol=sym)
    if executor is not None and owned_before:
        try_recover_session_accounting_deficits(engine, st, session, symbol=sym, executor=executor)
    ledger_flat_before = (
        st.accounting is not None and st.accounting.long_qty <= 0 and st.accounting.short_qty <= 0
    )
    if ledger_flat_before and not owned_before:
        ext = {"ok": True, "skipped": "ledger_already_flat", "ledger_flat": True}
    else:
        ext = recover_attributed_external_position_closures(engine, st, session, symbol=sym, executor=executor)
    out["external_closure_recovery"] = ext

    assessment = assess_historical_session_retirement(
        session=session,
        exchange_snapshot=snap,
        worker_state=st,
        position_authority=pa,
    )
    out["retirement_assessment"] = assessment
    if not assessment.get("ok"):
        out["ok"] = False
        out["blocked"] = True
        out["reason"] = assessment.get("reason")
        return out

    root = exec_root or resolve_real_exec_dir()
    path = root / f"{sym}_{live_setup_id.replace('/', '_')}_real_exec.json"
    backup_path = None
    if path.is_file():
        backup_path = _session_backup_path(root, sym, live_setup_id, prefix="pre_historical_retirement")
        shutil.copy2(path, backup_path)

    worker_archive = export_worker_archive(engine, st)
    mode = assessment.get("mode")
    mapping = dict(_entry_row(session))
    meta: dict[str, Any] = {"outcome": FLAT_OUTCOME, **mapping, "historical_retirement_mode": mode}

    incomplete = mode == "operator_authorized_incomplete" or bool(
        assessment.get("unresolved_external") or assessment.get("accounting_discrepancy")
    )
    if incomplete:
        session["historical_accounting_incomplete"] = True
        session["historical_accounting_incomplete_at"] = _utc_stamp()
        session["physical_exchange_flat_at_retirement"] = snap
        if mode == "operator_authorized_incomplete":
            session["entry_submit_status"] = HISTORICAL_INCOMPLETE_ACCOUNTING_STATUS
        discrepancy = dict(session.get("accounting_position_discrepancy") or {})
        if assessment.get("ledger_residual"):
            discrepancy.setdefault("conflicts", [])
            if "ledger_residual_at_retirement" not in discrepancy.get("conflicts", []):
                discrepancy["conflicts"] = list(discrepancy.get("conflicts") or []) + ["ledger_residual_at_retirement"]
            discrepancy["ledger_residual_at_retirement"] = assessment.get("ledger_residual")
        session["accounting_position_discrepancy"] = discrepancy

    archive_path = archive_historical_trade_with_worker_evidence(
        session,
        symbol=sym,
        live_setup_id=live_setup_id,
        preview=preview,
        worker_archive=worker_archive,
        incomplete_accounting=incomplete,
    )
    meta["archive_path"] = str(archive_path)

    if mode == "operator_authorized_incomplete":
        session["real_session_active"] = False
        session["pending_entry_session_active"] = False
        session["entry_terminal_outcome"] = FLAT_OUTCOME
        session["trade_generation"] = decision_tg + 1
        session["historical_retirement_completed_at"] = _utc_stamp()
        from .hlm_worker_engine_v1 import retire_worker_trade_for_completed_session

        retire_worker_trade_for_completed_session(session, reason="historical_incomplete_operator_authorized", executor=None)
    else:
        preserved_discrepancy = dict(session.get("accounting_position_discrepancy") or {})
        _apply_flat_session_release(
            session,
            preview=preview,
            mapping=mapping,
            meta=meta,
            exchange_snapshot=snap,
        )
        if preserved_discrepancy:
            session["accounting_position_discrepancy"] = preserved_discrepancy
            session["historical_accounting_incomplete"] = True
        session.pop("accounting_recovery_pending", None)
        session.pop("exchange_flat_accounting_incomplete", None)
        if str(session.get("entry_submit_status") or "") == FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS:
            session["entry_submit_status"] = FLAT_RECONCILE_STATUS

    _maybe_release_symbol_guard(session, symbol=sym, live_setup_id=live_setup_id)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(session, indent=2), encoding="utf-8")
    os.replace(tmp, path)
    if preview is not None and preview_root is not None and persist_preview:
        save_preview(preview, root=preview_root)
    save_real_session(session, root=root)

    from .hlm_live_real_audit_v1 import append_audit_event

    append_audit_event(
        symbol=sym,
        live_setup_id=live_setup_id,
        event_type="historical_session_retired",
        payload={
            "operator": operator,
            "mode": mode,
            "trade_generation_before": decision_tg,
            "trade_generation_after": session.get("trade_generation"),
            "incomplete_accounting": incomplete,
            "archive_path": str(archive_path),
            "backup_path": str(backup_path) if backup_path else None,
            "actual_exchange_writes": 0,
        },
    )
    out["released"] = True
    out["mode"] = mode
    out["archive_path"] = str(archive_path)
    out["backup_path"] = str(backup_path) if backup_path else None
    out["entry_submit_status"] = session.get("entry_submit_status")
    out["trade_generation"] = session.get("trade_generation")
    return out