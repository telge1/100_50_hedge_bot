"""Central REST position reconciliation after applied WS executions (Phase 1 BE prep)."""

from __future__ import annotations

import hashlib
import time
from decimal import Decimal
from typing import Any

from .position_authority_integration import (
    accounting_hint_from_values,
    apply_authoritative_position_authority_to_session,
    update_position_authority_from_reconcile,
)
from .reconciliation_port_guard import require_productive_reconciliation_ports
from .reconciliation_runtime_ports import reconciliation_runtime_ports

SCHEMA_VERSION = "hlm_confirmed_position_snapshot_v1"
STATUS_CONFIRMED = "confirmed"
STATUS_PENDING = "pending_rest"
STATUS_STALE = "stale"
STATUS_MISMATCH = "mismatch_blocked"

_DEFAULT_MAX_ATTEMPTS = 3
_POST_FILL_REST_RETRY_DELAY_SEC: float = 1.0


def _sleep_retry_delay(delay: float = _POST_FILL_REST_RETRY_DELAY_SEC) -> None:
    time.sleep(delay)


def _trace(event_type: str, payload: dict[str, Any], *, symbol: str | None = None) -> None:
    hook = reconciliation_runtime_ports().trace_execution
    if hook is None:
        return
    try:
        hook(stage="worker", event_type=event_type, payload=payload, symbol=symbol)
    except Exception:
        pass


def _merge_reconcile_trace_diagnostics(
    reconcile_trace_diagnostics: dict[str, Any] | None,
    payload: dict[str, Any],
) -> dict[str, Any]:
    if not reconcile_trace_diagnostics:
        return payload
    merged = dict(payload)
    merged.update(reconcile_trace_diagnostics)
    return merged


def _ledger_state_type() -> type[Any] | None:
    return reconciliation_runtime_ports().accounting_state_type


def _recovery_gate(session_doc: dict[str, Any]) -> None:
    gate = reconciliation_runtime_ports().reconcile_execution_accounting_recovery_gate
    if gate is not None:
        gate(session_doc)


def _dec(val: Any) -> Decimal:
    if val is None:
        return Decimal("0")
    try:
        return Decimal(str(val))
    except Exception:
        return Decimal("0")


def collect_newly_applied_execution_ids(worker_results: list[dict[str, Any]] | None) -> list[str]:
    out: list[str] = []
    for row in worker_results or []:
        if str(row.get("applied") or "") != "applied":
            continue
        eid = str(row.get("exec_id") or "").strip()
        if eid and eid not in out:
            out.append(eid)
    return out


def collect_newly_applied_execution_applies(
    worker_results: list[dict[str, Any]] | None,
) -> list[tuple[str, str]]:
    """(exchange_exec_id, order_id) pairs for fills applied on this worker tick."""
    out: list[tuple[str, str]] = []
    seen_pairs: set[tuple[str, str]] = set()
    for row in worker_results or []:
        if str(row.get("applied") or "") != "applied":
            continue
        eid = str(row.get("exec_id") or "").strip()
        oid = str(row.get("order_id") or "").strip()
        if not eid or not oid:
            continue
        pair = (eid, oid)
        if pair not in seen_pairs:
            seen_pairs.add(pair)
            out.append(pair)
    return out


def _position_revision(
    *,
    long_qty: Decimal,
    long_avg: Decimal | None,
    short_qty: Decimal,
    short_avg: Decimal | None,
    ledger_revision: str,
) -> str:
    h = hashlib.sha256()
    h.update(ledger_revision.encode())
    h.update(format(long_qty, "f").encode())
    h.update(format(short_qty, "f").encode())
    h.update((format(long_avg, "f") if long_avg is not None else "").encode())
    h.update((format(short_avg, "f") if short_avg is not None else "").encode())
    return h.hexdigest()[:20]


def _avg_from_norm(norm: dict[str, Any], leg: str) -> Decimal | None:
    key = "long_avg" if leg == "long" else "short_avg"
    raw = norm.get(key) or norm.get(f"{leg}_avg_price")
    if raw is None:
        return None
    try:
        d = Decimal(str(raw))
        return d if d > 0 else None
    except Exception:
        return None


def _invalidate_snapshot(
    session_doc: dict[str, Any],
    *,
    applied_execution_ids: list[str],
    ledger_revision: str,
) -> None:
    prev = dict(session_doc.get("confirmed_position_snapshot") or {})
    pending = list(prev.get("pending_execution_ids") or [])
    for eid in applied_execution_ids:
        if eid not in pending:
            pending.append(eid)
    session_doc["confirmed_position_snapshot"] = {
        **prev,
        "schema": SCHEMA_VERSION,
        "status": STATUS_PENDING,
        "pending_execution_ids": pending[-50:],
        "ledger_revision_at_pending": ledger_revision,
        "invalidated_at": time.time(),
        "reconciliation_blockers": list(prev.get("reconciliation_blockers") or []),
    }
    _trace(
        "post_fill_snapshot_invalidated",
        {"execution_ids": applied_execution_ids, "ledger_revision": ledger_revision},
        symbol=str(session_doc.get("symbol") or ""),
    )


def dependent_position_writes_blocked(
    session_doc: dict[str, Any] | None,
    *,
    caller: str | None = None,
    blocked_action: str | None = None,
) -> bool:
    doc = session_doc or {}
    snap = doc.get("confirmed_position_snapshot")
    if not isinstance(snap, dict):
        return False
    st = str(snap.get("status") or "")
    blocked = False
    decision_reason = "position_reconciliation_clear"
    if st == STATUS_CONFIRMED:
        blocked = bool(snap.get("reconciliation_blockers"))
        decision_reason = "confirmed_with_reconciliation_blockers" if blocked else decision_reason
    elif st in (STATUS_PENDING, STATUS_STALE, STATUS_MISMATCH):
        blocked = True
        decision_reason = f"snapshot_status_{st}"
    if not blocked:
        return False
    try:
        from datetime import datetime, timezone

        from hlm.observability import ComponentId, log_decision
        from hlm.observability.context import get_observability_context

        sym = str(doc.get("symbol") or "").upper()
        live_sid = str(doc.get("live_setup_id") or "")
        setup_id = live_sid.replace("-live", "") if live_sid.endswith("-live") else live_sid
        pa = doc.get("position_authority") if isinstance(doc.get("position_authority"), dict) else {}
        blockers = list(snap.get("reconciliation_blockers") or [])
        ctx = get_observability_context()
        log_decision(
            ComponentId.RECONCILIATION,
            event_name="dependent_position_writes_blocked",
            message="Dependent position writes blocked pending reconciliation",
            decision="block",
            rejection_reason="position_reconciliation_pending",
            inputs={
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "symbol": sym or None,
                "live_setup_id": live_sid or None,
                "setup_id": setup_id or None,
                "primary_side": doc.get("primary_side"),
                "trade_generation": doc.get("trade_generation"),
                "state_revision": doc.get("state_revision"),
                "snapshot_status": st,
                "reconciliation_blockers": blockers,
                "snapshot_trade_generation": snap.get("trade_generation"),
                "observation_sequence": pa.get("observation_seq") or pa.get("confirmation_seq"),
                "correlation_id": getattr(ctx, "correlation_id", None),
                "caller": caller,
                "blocked_action": blocked_action,
                "decision_reason": decision_reason,
            },
        )
    except Exception:
        pass
    return True


def durable_pa_persist_failure_blocks_worker_economics(
    session_doc: dict[str, Any] | None,
    *,
    trade_generation: Any = None,
    unresolved_pa_persist_fault: bool = False,
) -> bool:
    """Scoped durable PA-persist failure only (not generic reconciliation stale)."""
    from .worker_dependent_evidence import PA_PERSIST_FAILURE_REASON

    if unresolved_pa_persist_fault:
        return True
    doc = session_doc or {}
    gen = trade_generation if trade_generation is not None else doc.get("trade_generation")
    snap = doc.get("confirmed_position_snapshot")
    if not isinstance(snap, dict):
        return False
    blockers = list(snap.get("reconciliation_blockers") or [])
    if PA_PERSIST_FAILURE_REASON not in blockers:
        return False
    snap_gen = snap.get("trade_generation")
    if gen is not None:
        if snap_gen is None:
            return False
        if str(gen) != str(snap_gen):
            return False
    status = str(snap.get("status") or "")
    if status == STATUS_CONFIRMED:
        return True
    return status in (STATUS_PENDING, STATUS_STALE, STATUS_MISMATCH)


def worker_position_economics_blocked(
    session_doc: dict[str, Any] | None,
    *,
    pa_persist_failed_this_tick: bool = False,
    pa_economics_latched: bool = False,
    unresolved_pa_persist_fault: bool = False,
) -> bool:
    if pa_persist_failed_this_tick or pa_economics_latched or unresolved_pa_persist_fault:
        return True
    return durable_pa_persist_failure_blocks_worker_economics(
        session_doc,
        unresolved_pa_persist_fault=unresolved_pa_persist_fault,
    )


def confirmed_snapshot(session_doc: dict[str, Any] | None) -> dict[str, Any] | None:
    snap = (session_doc or {}).get("confirmed_position_snapshot")
    if not isinstance(snap, dict):
        return None
    if str(snap.get("status") or "") != STATUS_CONFIRMED:
        return None
    return snap


def accounting_for_order_functions(
    session_doc: dict[str, Any] | None,
    ledger: Any | None,
) -> Any | None:
    """Merge confirmed REST sizes/avgs with ledger PnL/fees (never overwrite realized/fees from REST)."""
    snap = confirmed_snapshot(session_doc)
    if ledger is None:
        if snap is None:
            return None
        sym = str(snap.get("symbol") or (session_doc or {}).get("symbol") or "").upper()
        live_sid = str(snap.get("live_setup_id") or (session_doc or {}).get("live_setup_id") or "")
        base = live_sid.replace("-live", "")
        long_q = _dec(snap.get("long_qty"))
        short_q = _dec(snap.get("short_qty"))
        long_avg = snap.get("long_avg")
        short_avg = snap.get("short_avg")
        fees = _dec(snap.get("fees_paid"))
        ledger_type = _ledger_state_type()
        if ledger_type is None:
            return None
        return ledger_type(
            hedge_setup_id=base,
            symbol=sym,
            original_main_position_qty=None,
            long_qty=long_q,
            long_avg=Decimal(str(long_avg)) if long_avg is not None else None,
            short_qty=short_q,
            short_avg=Decimal(str(short_avg)) if short_avg is not None else None,
            realized_gross_pnl=Decimal("0"),
            fees_paid=fees,
            funding_net=Decimal("0"),
            fill_count=0,
            ledger_revision=str(snap.get("ledger_revision") or ""),
            data_source="CONFIRMED_POSITION_SNAPSHOT",
            accounting_status="ok",
        )
    if snap is None:
        return ledger
    long_q = _dec(snap.get("long_qty"))
    short_q = _dec(snap.get("short_qty"))
    long_avg = snap.get("long_avg")
    short_avg = snap.get("short_avg")
    ledger_type = _ledger_state_type()
    if ledger_type is None:
        return ledger
    return ledger_type(
        hedge_setup_id=ledger.hedge_setup_id,
        symbol=ledger.symbol,
        original_main_position_qty=ledger.original_main_position_qty,
        long_qty=long_q,
        long_avg=Decimal(str(long_avg)) if long_avg is not None else ledger.long_avg,
        short_qty=short_q,
        short_avg=Decimal(str(short_avg)) if short_avg is not None else ledger.short_avg,
        realized_gross_pnl=ledger.realized_gross_pnl,
        fees_paid=ledger.fees_paid,
        funding_net=ledger.funding_net,
        fill_count=ledger.fill_count,
        ledger_revision=ledger.ledger_revision,
        data_source="CONFIRMED_POSITION_SNAPSHOT",
        accounting_status="ok" if ledger.accounting_status == "ok" else ledger.accounting_status,
    )


def adopt_post_yield_position_read(
    *,
    session_doc: dict[str, Any],
    reconcile: dict[str, Any] | None,
    ledger: Any | None,
    symbol: str,
    live_setup_id: str,
) -> dict[str, Any]:
    """Replace the pre-yield confirmed snapshot with this REST read.

    A failed or unreadable read is unknown, not flat, and the previous
    positive snapshot is not kept for a later hedge authorization.
    """
    session_doc.pop("confirmed_position_snapshot", None)
    session_doc.pop("position_authority", None)
    reason = "post_yield_position_unconfirmed"
    ledger = _ledger_for_post_yield_publish(ledger, symbol)
    if not isinstance(reconcile, dict) or ledger is None:
        _mark_post_yield_position_unknown(session_doc, reason=reason)
        return {"ok": False, "confirmed": False, "unknown": True, "reason": reason}
    norm, bundle = update_position_authority_from_reconcile(
        symbol=symbol,
        live_setup_id=live_setup_id,
        trade_generation=session_doc.get("trade_generation"),
        reconcile=reconcile,
        accounting=accounting_hint_from_values(long_qty=ledger.long_qty, short_qty=ledger.short_qty),
    )
    if not norm.get("ok"):
        reason = str(norm.get("reason") or reason)
        _mark_post_yield_position_unknown(session_doc, reason=reason)
        return {"ok": False, "confirmed": False, "unknown": True, "reason": reason}
    snap = _publish_confirmed(
        session_doc=session_doc,
        ledger=ledger,
        norm=norm,
        authority_bundle=bundle,
        applied_batch=[],
        rest_meta={"source": "post_yield_position_read"},
        trade_generation=session_doc.get("trade_generation"),
        live_setup_id=live_setup_id,
    )
    session_doc.pop("opening_writes_blocked", None)
    return {
        "ok": True,
        "confirmed": True,
        "unknown": False,
        "long_qty": snap.get("long_qty"),
        "short_qty": snap.get("short_qty"),
        "reason": None,
    }


def _ledger_for_post_yield_publish(ledger: Any, symbol: str) -> Any | None:
    ledger_type = _ledger_state_type()
    if ledger_type is not None and isinstance(ledger, ledger_type):
        return ledger
    if ledger is None:
        return None
    if ledger_type is None:
        return None
    try:
        return ledger_type(
            hedge_setup_id=str(getattr(ledger, "hedge_setup_id", "") or ""),
            symbol=str(getattr(ledger, "symbol", None) or symbol),
            original_main_position_qty=getattr(ledger, "original_main_position_qty", None),
            long_qty=Decimal(str(getattr(ledger, "long_qty", "0") or "0")),
            long_avg=getattr(ledger, "long_avg", None),
            short_qty=Decimal(str(getattr(ledger, "short_qty", "0") or "0")),
            short_avg=getattr(ledger, "short_avg", None),
            realized_gross_pnl=Decimal(str(getattr(ledger, "realized_gross_pnl", "0") or "0")),
            fees_paid=Decimal(str(getattr(ledger, "fees_paid", "0") or "0")),
            funding_net=Decimal(str(getattr(ledger, "funding_net", "0") or "0")),
            fill_count=int(getattr(ledger, "fill_count", 0) or 0),
            ledger_revision=str(getattr(ledger, "ledger_revision", "") or ""),
            data_source=str(getattr(ledger, "data_source", None) or "post_yield"),
            accounting_status=str(getattr(ledger, "accounting_status", None) or "ok"),
        )
    except Exception:
        return None


def _mark_post_yield_position_unknown(session_doc: dict[str, Any], *, reason: str) -> None:
    session_doc["confirmed_position_snapshot"] = {
        "schema": SCHEMA_VERSION,
        "status": STATUS_STALE,
        "reconciliation_blockers": [reason],
        "discarded_pre_yield_snapshot": True,
    }
    session_doc["opening_writes_blocked"] = True


def fresh_positions_from_confirmed_snapshot(session_doc: dict[str, Any]) -> dict[str, Any] | None:
    snap = confirmed_snapshot(session_doc)
    if not snap:
        return None
    out: dict[str, Any] = {
        "long_qty": snap.get("long_qty"),
        "short_qty": snap.get("short_qty"),
        "source": "confirmed_position_snapshot",
    }
    if snap.get("long_avg") is not None:
        out["long_avg"] = snap.get("long_avg")
    if snap.get("short_avg") is not None:
        out["short_avg"] = snap.get("short_avg")
    return out


def _publish_confirmed(
    *,
    session_doc: dict[str, Any],
    ledger: Any,
    norm: dict[str, Any],
    authority_bundle: dict[str, Any],
    applied_batch: list[str],
    rest_meta: dict[str, Any],
    trade_generation: Any,
    live_setup_id: str,
) -> dict[str, Any]:
    long_q = _dec(norm.get("long_qty"))
    short_q = _dec(norm.get("short_qty"))
    long_avg = None
    short_avg = None
    if authority_bundle.get("long_avg_price") is not None:
        long_avg = _dec(authority_bundle.get("long_avg_price"))
    if authority_bundle.get("short_avg_price") is not None:
        short_avg = _dec(authority_bundle.get("short_avg_price"))
    if long_avg is None or long_avg <= 0:
        long_avg = ledger.long_avg
    if short_avg is None or short_avg <= 0:
        short_avg = ledger.short_avg
    pos_rev = _position_revision(
        long_qty=long_q,
        long_avg=long_avg,
        short_qty=short_q,
        short_avg=short_avg,
        ledger_revision=ledger.ledger_revision,
    )
    prev_snap = session_doc.get("confirmed_position_snapshot")
    prev_seq = 0
    if isinstance(prev_snap, dict):
        try:
            prev_seq = int(prev_snap.get("rest_confirmation_seq") or 0)
        except (TypeError, ValueError):
            prev_seq = 0
    rest_confirmation_seq = prev_seq + 1
    snap = {
        "schema": SCHEMA_VERSION,
        "status": STATUS_CONFIRMED,
        "symbol": ledger.symbol,
        "live_setup_id": live_setup_id,
        "trade_generation": trade_generation,
        "long_qty": format(long_q, "f"),
        "short_qty": format(short_q, "f"),
        "long_avg": format(long_avg, "f") if long_avg is not None else None,
        "short_avg": format(short_avg, "f") if short_avg is not None else None,
        "realized_gross_pnl": format(ledger.realized_gross_pnl, "f"),
        "fees_paid": format(ledger.fees_paid, "f"),
        "funding_net": format(ledger.funding_net, "f"),
        "ledger_revision": ledger.ledger_revision,
        "position_revision": pos_rev,
        "last_applied_execution_ids": applied_batch[-50:],
        "pending_execution_ids": [],
        "reconciliation_blockers": [],
        "rest_freshness": rest_meta,
        "position_authority": authority_bundle,
        "confirmed_at": time.time(),
        "rest_confirmation_seq": rest_confirmation_seq,
    }
    session_doc["confirmed_position_snapshot"] = snap
    session_doc["position_authority"] = authority_bundle

    apply_authoritative_position_authority_to_session(
        session_doc,
        authority_bundle,
        accounting=accounting_hint_from_values(long_qty=ledger.long_qty, short_qty=ledger.short_qty),
    )

    _recovery_gate(session_doc)
    _trace(
        "post_fill_snapshot_confirmed",
        {
            "position_revision": pos_rev,
            "long_qty": snap["long_qty"],
            "short_qty": snap["short_qty"],
            "execution_ids": applied_batch,
        },
        symbol=ledger.symbol,
    )
    return snap


def reconcile_after_worker_fills(
    *,
    symbol: str,
    live_setup_id: str,
    session_doc: dict[str, Any],
    ledger: Any | None,
    applied_execution_ids: list[str],
    executor: Any | None,
    ws_position_hint: dict[str, Any] | None = None,
    max_attempts: int = _DEFAULT_MAX_ATTEMPTS,
    block_snapshot_current: bool = False,
    reconcile_trace_diagnostics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Mandatory REST reconcile after newly applied fills. Persists confirmed_position_snapshot on session_doc.
    """
    out: dict[str, Any] = {"ok": True, "skipped": True, "actual_exchange_writes": 0}
    if ledger is None:
        out["reason"] = "no_ledger"
        return out
    require_productive_reconciliation_ports()
    sym = symbol.upper()
    retry_pending = False
    batch: list[str] = []
    if applied_execution_ids:
        batch = list(applied_execution_ids)
        _invalidate_snapshot(
            session_doc,
            applied_execution_ids=applied_execution_ids,
            ledger_revision=ledger.ledger_revision,
        )
    else:
        snap = session_doc.get("confirmed_position_snapshot")
        if isinstance(snap, dict) and snap.get("status") in (
            STATUS_PENDING,
            STATUS_STALE,
            STATUS_MISMATCH,
        ):
            batch = list(snap.get("pending_execution_ids") or [])
            retry_pending = True
            out = {
                "ok": False,
                "skipped": False,
                "retry_pending_reconcile": True,
                "actual_exchange_writes": 0,
            }
            _trace(
                "post_fill_rest_reconcile_retry_tick",
                {"status": snap.get("status"), "pending_execution_ids": batch},
                symbol=sym,
            )
        elif (
            isinstance(snap, dict)
            and snap.get("status") == STATUS_CONFIRMED
            and snap.get("ledger_revision") == ledger.ledger_revision
            and not block_snapshot_current
        ):
            out["skipped"] = True
            out["reason"] = "snapshot_current"
            out["confirmed_position_snapshot"] = snap
            _trace(
                "post_fill_rest_reconcile_started",
                _merge_reconcile_trace_diagnostics(
                    reconcile_trace_diagnostics,
                    {
                        "attempt": 0,
                        "execution_ids": [],
                        "ledger_revision": ledger.ledger_revision,
                        "reconcile_skipped": True,
                        "skip_or_reconcile_reason": "snapshot_current",
                    },
                ),
                symbol=sym,
            )
            return out
        elif block_snapshot_current:
            batch = []
            out = {
                "ok": True,
                "skipped": False,
                "reason": "fresh_rest_required",
                "actual_exchange_writes": 0,
            }
        else:
            return out
    if executor is None or not hasattr(executor, "reconcile_positions"):
        blockers = ["position_reconcile_no_executor"]
        session_doc["confirmed_position_snapshot"]["status"] = STATUS_STALE
        session_doc["confirmed_position_snapshot"]["reconciliation_blockers"] = blockers
        session_doc["opening_writes_blocked"] = True
        out.update({"ok": False, "blocked": True, "blockers": blockers})
        return out

    trade_generation = session_doc.get("trade_generation")
    accounting_hint = accounting_hint_from_values(long_qty=ledger.long_qty, short_qty=ledger.short_qty)
    attempts = 0
    last_reason = None

    while attempts < max_attempts:
        attempts += 1
        skip_or_reconcile_reason = out.get("reason")
        if retry_pending:
            skip_or_reconcile_reason = skip_or_reconcile_reason or "retry_pending_reconcile"
        elif applied_execution_ids:
            skip_or_reconcile_reason = skip_or_reconcile_reason or "applied_execution_ids"
        elif block_snapshot_current:
            skip_or_reconcile_reason = skip_or_reconcile_reason or "fresh_rest_required"
        _trace(
            "post_fill_rest_reconcile_started",
            _merge_reconcile_trace_diagnostics(
                reconcile_trace_diagnostics,
                {
                    "attempt": attempts,
                    "execution_ids": batch,
                    "ledger_revision": ledger.ledger_revision,
                    "reconcile_skipped": False,
                    "skip_or_reconcile_reason": skip_or_reconcile_reason,
                },
            ),
            symbol=sym,
        )
        try:
            raw = executor.reconcile_positions(symbol=sym)
        except Exception as exc:
            last_reason = f"reconcile_exception:{exc.__class__.__name__}"
            _trace("post_fill_rest_reconcile_failed", {"attempt": attempts, "reason": last_reason}, symbol=sym)
            if attempts < max_attempts:
                _sleep_retry_delay()
            continue

        norm, authority_bundle = update_position_authority_from_reconcile(
            symbol=sym,
            live_setup_id=live_setup_id,
            trade_generation=trade_generation,
            reconcile=raw if isinstance(raw, dict) else {"ok": True, "positions": raw},
            accounting=accounting_hint,
            ws_position_hint=ws_position_hint,
        )
        read_meta = (raw or {}).get("positions_read") if isinstance(raw, dict) else {}
        rest_meta = {
            "attempt": attempts,
            "transport_ok": bool((raw or {}).get("ok")),
            "observation_timestamp": (read_meta or {}).get("observation_timestamp"),
            "received_timestamp": (read_meta or {}).get("received_timestamp"),
            "freshness": authority_bundle.get("freshness"),
        }

        if not norm.get("ok"):
            last_reason = str(norm.get("reason") or "normalize_failed")
            _trace(
                "post_fill_rest_reconcile_failed",
                {"attempt": attempts, "reason": last_reason, "norm": norm},
                symbol=sym,
            )
            if attempts < max_attempts:
                _sleep_retry_delay()
            continue

        conflicts = list(authority_bundle.get("conflicts") or [])
        rest_long = _dec(norm.get("long_qty"))
        rest_short = _dec(norm.get("short_qty"))
        ledger_long = ledger.long_qty
        ledger_short = ledger.short_qty

        mismatch = rest_long != ledger_long or rest_short != ledger_short
        acct_conflict = any(
            c in conflicts for c in ("accounting_long_mismatch", "accounting_short_mismatch")
        )

        _trace(
            "post_fill_rest_reconcile_result",
            {
                "attempt": attempts,
                "rest_long": format(rest_long, "f"),
                "rest_short": format(rest_short, "f"),
                "ledger_long": format(ledger_long, "f"),
                "ledger_short": format(ledger_short, "f"),
                "conflicts": conflicts,
                "qty_mismatch": mismatch,
            },
            symbol=sym,
        )

        if mismatch or acct_conflict:
            last_reason = "rest_ledger_qty_mismatch" if mismatch else "authority_accounting_conflict"
            if attempts < max_attempts:
                _trace(
                    "post_fill_rest_reconcile_retry",
                    {"attempt": attempts, "reason": last_reason},
                    symbol=sym,
                )
                _sleep_retry_delay()
                continue
            try:
                from hlm.observability import ComponentId, log_decision

                setup_id = str(live_setup_id or "").replace("-live", "")
                log_decision(
                    ComponentId.RECONCILIATION,
                    event_name="post_fill_rest_ledger_mismatch",
                    message="Post-fill REST reconciliation qty or authority mismatch",
                    decision="block",
                    rejection_reason=last_reason,
                    inputs={
                        "rest_long": format(rest_long, "f"),
                        "rest_short": format(rest_short, "f"),
                        "ledger_long": format(ledger_long, "f"),
                        "ledger_short": format(ledger_short, "f"),
                        "accounting_long": accounting_hint.get("long_qty")
                        if isinstance(accounting_hint, dict)
                        else None,
                        "accounting_short": accounting_hint.get("short_qty")
                        if isinstance(accounting_hint, dict)
                        else None,
                        "trade_generation": trade_generation,
                        "live_setup_id": live_setup_id,
                        "setup_id": setup_id or None,
                        "primary_side": session_doc.get("primary_side"),
                        "mismatch_reason": last_reason,
                        "authority_conflicts": conflicts,
                    },
                )
            except Exception:
                pass
            blockers = [last_reason]
            session_doc["confirmed_position_snapshot"] = {
                **(session_doc.get("confirmed_position_snapshot") or {}),
                "schema": SCHEMA_VERSION,
                "status": STATUS_MISMATCH if mismatch else STATUS_STALE,
                "reconciliation_blockers": blockers,
                "rest_freshness": rest_meta,
                "position_authority": authority_bundle,
                "pending_execution_ids": batch,
            }
            session_doc["opening_writes_blocked"] = True
            apply_authoritative_position_authority_to_session(
                session_doc,
                authority_bundle,
                accounting=accounting_hint,
            )
            session_doc["position_authority"] = authority_bundle
            out.update(
                {
                    "ok": False,
                    "blocked": True,
                    "attempts": attempts,
                    "reason": last_reason,
                    "blockers": blockers,
                    "position_authority": authority_bundle,
                }
            )
            return out

        snap = _publish_confirmed(
            session_doc=session_doc,
            ledger=ledger,
            norm=norm,
            authority_bundle=authority_bundle,
            applied_batch=batch,
            rest_meta=rest_meta,
            trade_generation=trade_generation,
            live_setup_id=live_setup_id,
        )
        session_doc.pop("opening_writes_blocked", None)
        out.update(
            {
                "skipped": False,
                "ok": True,
                "confirmed": True,
                "attempts": attempts,
                "confirmed_position_snapshot": snap,
            }
        )
        return out

    blockers = [last_reason or "reconcile_exhausted"]
    session_doc["confirmed_position_snapshot"] = {
        **(session_doc.get("confirmed_position_snapshot") or {}),
        "schema": SCHEMA_VERSION,
        "status": STATUS_STALE,
        "reconciliation_blockers": blockers,
        "pending_execution_ids": batch,
    }
    session_doc["opening_writes_blocked"] = True
    out.update({"ok": False, "blocked": True, "attempts": attempts, "blockers": blockers})
    return out