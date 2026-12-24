"""Targeted REST execution/list recovery into the worker ledger (canonical pipeline)."""

from __future__ import annotations

import logging
import threading
import time
from decimal import Decimal
from typing import Any

from .hlm_fast_execution_v1 import classify_raw_execution
from .hlm_order_authority_v1 import observation_lifecycle_evidence
from .hlm_setup_actions_v1 import MAIN_LONG_OPEN
from .hlm_worker_ownership_v1 import classify_event_ownership

logger = logging.getLogger(__name__)

_RECOVERY_LOCK = threading.Lock()
_INFLIGHT: set[str] = set()
_COOLDOWN_UNTIL: dict[str, float] = {}
_COOLDOWN_SEC = 8.0


def _dec(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        d = Decimal(str(val))
    except Exception:
        return None
    return d if d.is_finite() else None


def ledger_exec_qty_for_order(st: Any, order_id: str) -> Decimal:
    oid = str(order_id or "").strip()
    if not oid:
        return Decimal("0")
    total = Decimal("0")
    for fill in getattr(st, "fills", None) or []:
        if str(getattr(fill, "order_id", "") or "") == oid:
            total += getattr(fill, "qty", Decimal("0"))
    return total


def accounting_deficit_for_owned_order(
    *,
    observation: dict[str, Any],
    worker_state: Any,
    session_doc: dict[str, Any],
) -> dict[str, Any]:
    """Compare owned order cumulative exec vs ledger — never fabricate fills."""
    lc = observation_lifecycle_evidence(observation)
    oid = str(lc.get("order_id") or observation.get("order_id") or "").strip()
    status = str(lc.get("order_status") or "")
    cum = _dec(lc.get("cum_exec_qty"))
    if not oid:
        return {"needs_recovery": False, "reason": "no_order_id"}
    if status not in ("Filled", "PartiallyFilled"):
        return {"needs_recovery": False, "reason": "order_not_executing", "order_status": status}
    if cum is None:
        return {"needs_recovery": False, "reason": "no_cum_exec_qty"}
    ledger_qty = ledger_exec_qty_for_order(worker_state, oid)
    tg = session_doc.get("trade_generation")
    if worker_state.recorded_trade_generation is not None and tg is not None:
        if int(worker_state.recorded_trade_generation) != int(tg):
            return {"needs_recovery": False, "reason": "stale_trade_generation"}
    deficit = cum - ledger_qty
    if deficit <= 0:
        return {
            "needs_recovery": False,
            "reason": "ledger_complete",
            "cum_exec_qty": format(cum, "f"),
            "ledger_qty": format(ledger_qty, "f"),
        }
    return {
        "needs_recovery": True,
        "order_id": oid,
        "cum_exec_qty": format(cum, "f"),
        "ledger_qty": format(ledger_qty, "f"),
        "deficit_qty": format(deficit, "f"),
        "order_status": status,
        "trade_generation": tg,
    }


def _recovery_key(symbol: str, order_id: str, trade_generation: Any) -> str:
    return f"{symbol.upper()}:{order_id}:{trade_generation}"


def _fill_present(worker_state: Any, exec_id: str) -> bool:
    eid = str(exec_id or "").strip()
    if not eid:
        return False
    for fill in getattr(worker_state, "fills", None) or []:
        if str(getattr(fill, "execution_id", "") or "") == eid:
            return True
    return False


def reconcile_recovery_exec_state(
    worker_state: Any,
    exec_id: str,
    *,
    order_id: str | None = None,
) -> None:
    """Allow ledger apply when durable dedupe/merge drifted ahead of persisted fills (tg18 class)."""
    from .hlm_fast_execution_v1 import composite_execution_identity, merge_book_slot_key

    eid = str(exec_id or "").strip()
    oid = str(order_id or "").strip() if order_id else ""
    if not eid:
        return
    if _fill_present(worker_state, eid) and not oid:
        return
    if oid:
        from hlm.accounting import accounting_fill_identity_key

        identity = composite_execution_identity(eid, oid)
        for fill in getattr(worker_state, "fills", None) or []:
            if accounting_fill_identity_key(fill) == identity:
                return
    else:
        identity = eid
    merged = getattr(worker_state, "merge_book", None)
    if merged is not None:
        slot = merge_book_slot_key(eid, oid) if oid else eid
        book_row = merged.merges.get(slot)
        if book_row is None and oid:
            book_row = merged.merged_for_exec_order(eid, oid)
        if book_row is not None and book_row.accounting_applied:
            book_row.accounting_applied = False
    dedupe = worker_state.dedupe_store()
    if dedupe.seen(identity):
        dedupe._seen.discard(identity)
        try:
            dedupe.save()
        except Exception:
            pass
        try:
            from .hlm_execution_trace_obs_v1 import emit_dedupe_membership

            emit_dedupe_membership(
                exec_id=eid,
                marker_present=False,
                ledger_present=False,
                resolver="reconcile_recovery_exec_state",
                result="unmarked_for_rest_apply",
                resolved=True,
                extra={"canonical_5b_correction": True, "accounting_applied": False},
            )
        except Exception:
            pass


def _accounting_readonly_order_manager(om: Any) -> Any:
    """Expose only execution-list reads; block mutation methods on the canonical manager."""

    class _AccountingReadOnlyOM:
        __slots__ = ("_inner",)

        def __init__(self, inner: Any) -> None:
            self._inner = inner

        def fetch_execution_list_result(self, **kwargs: Any) -> Any:
            return self._inner.fetch_execution_list_result(**kwargs)

        def __getattr__(self, name: str) -> Any:
            raise AttributeError(f"accounting recovery OM forbids {name}")

    if om is None:
        return None
    if hasattr(om, "fetch_execution_list_result"):
        return _AccountingReadOnlyOM(om)
    return None


def resolve_order_manager_for_accounting_recovery(executor: Any | None) -> Any | None:
    """Load OM for GET /v5/execution/list — private read only; not gated by REAL write arming."""
    import os

    from .hlm_canonical_order_manager_v1 import load_canonical_order_manager

    try:
        from .hlm_bybit_readonly_v1 import assert_private_read_allowed

        assert_private_read_allowed()
        return _accounting_readonly_order_manager(load_canonical_order_manager(require_credentials=True))
    except Exception:
        pass
    if executor is None:
        return None
    injected = getattr(executor, "_om", None)
    if injected is not None and hasattr(injected, "fetch_execution_list_result"):
        try:
            from .hlm_execution_trace_v1 import maybe_wrap_order_manager_for_trace

            return _accounting_readonly_order_manager(maybe_wrap_order_manager_for_trace(injected))
        except Exception:
            return _accounting_readonly_order_manager(injected)
    allow_test_om = os.environ.get("HLM_ALLOW_ACCOUNTING_RECOVERY_TEST_OM", "").strip() == "1"
    if allow_test_om and hasattr(executor, "_om_or_load"):
        try:
            from .hlm_live_p6_real_gate_v1 import real_execution_armed

            if real_execution_armed():
                return _accounting_readonly_order_manager(executor._om_or_load())
        except Exception:
            pass
        try:
            return _accounting_readonly_order_manager(executor._om_or_load())
        except Exception:
            return None
    if hasattr(executor, "_om_or_load") and not allow_test_om:
        try:
            from .hlm_live_p6_real_gate_v1 import real_execution_armed

            if real_execution_armed():
                return _accounting_readonly_order_manager(executor._om_or_load())
        except Exception:
            return None
    return None


def _fetch_execution_pages(om: Any, *, symbol: str, order_id: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    cursor: str | None = None
    pages = 0
    t0 = time.monotonic()
    for _ in range(8):
        if hasattr(om, "fetch_execution_list_result"):
            page = om.fetch_execution_list_result(symbol=symbol, order_id=order_id, cursor=cursor, limit=100)
        else:
            break
        pages += 1
        if not page or not page.get("ok"):
            break
        part = page.get("list") or []
        if isinstance(part, list):
            rows.extend([r for r in part if isinstance(r, dict)])
        try:
            from .hlm_execution_trace_obs_v1 import emit_accounting_recovery

            emit_accounting_recovery(
                phase="pagination",
                symbol=symbol,
                order_id=order_id,
                page=pages,
                page_ok=bool(page and page.get("ok")),
                page_row_count=len(part) if isinstance(part, list) else 0,
                has_more=bool(page.get("nextPageCursor") or page.get("next_page_cursor")) if page else False,
            )
        except Exception:
            pass
        cursor = page.get("nextPageCursor") or page.get("next_page_cursor")
        if not cursor:
            break
    try:
        from .hlm_execution_trace_obs_v1 import duration_ms, emit_accounting_recovery

        emit_accounting_recovery(
            phase="rest_request_completed",
            symbol=symbol,
            order_id=order_id,
            rest_row_count=len(rows),
            pages=pages,
            rest_rtt_ms=duration_ms(t0),
        )
    except Exception:
        pass
    return rows


def _row_link_binds_requested_order(
    row: dict[str, Any], *, session_doc: dict[str, Any], order_link_id: Any, requested_oid: str,
) -> bool:
    """Validate REST identity before either imputing an ID or ingesting the row."""
    from .hlm_order_exchange_lifecycle_integration_v1 import (
        _LIFECYCLE_BOUND_ORDER_KEY,
        order_binding_matches_session,
        order_map_binding_matches_session,
    )

    row_link = str(row.get("orderLinkId") or row.get("order_link_id") or "").strip()
    observed_link = str(order_link_id or "").strip()
    row_oid = str(row.get("orderId") or row.get("order_id") or "").strip()
    if (row_oid and row_oid != requested_oid) or (not row_oid and not row_link):
        return False
    if row_link and observed_link and row_link != observed_link:
        return False
    link = row_link or observed_link
    current = False

    def matches(bound_oid: str, bound_link: str) -> bool:
        return bound_oid == requested_oid and (not link or link == bound_link)

    def contradicts(bound_oid: str, bound_link: str) -> bool:
        return bool(
            (link and link == bound_link and bound_oid and bound_oid != requested_oid)
            or (bound_oid == requested_oid and link and bound_link and bound_link != link)
        )

    for ref, mapped in (session_doc.get("order_map") or {}).items():
        if not isinstance(mapped, dict):
            continue
        oid, mapped_link = (str(mapped.get(k) or "") for k in ("order_id", "order_link_id"))
        if contradicts(oid, mapped_link):
            return False
        if matches(oid, mapped_link):
            proof = order_map_binding_matches_session(session_doc, ref, mapped)
            if proof is False:
                return False
            current |= proof is True

    lifecycle = session_doc.get("hedge_lifecycle_p1hfg") or {}
    for action, key in _LIFECYCLE_BOUND_ORDER_KEY.items():
        oid = str(lifecycle.get(key) or "")
        bound_link = str(lifecycle.get(key.replace("_order_id", "_order_link_id")) or "")
        if contradicts(oid, bound_link):
            return False
        if matches(oid, bound_link):
            gen_key = ("confirmed_hedge_entry_trade_generation" if action == "HEDGE_OPEN_50"
                       else key.replace("_order_id", "_trade_generation"))
            proof = order_binding_matches_session(
                session_doc, lifecycle, order_link_id=bound_link, trade_generation=lifecycle.get(gen_key)
            )
            if proof is False:
                return False
            current |= proof is True

    for leg in (session_doc.get("exit_legs") or {}).values():
        if not isinstance(leg, dict) or not leg.get("native_order_bound"):
            continue
        oid, bound_link = (str(leg.get(k) or "") for k in ("order_id", "order_link_id"))
        if contradicts(oid, bound_link):
            return False
        if matches(oid, bound_link):
            proof = order_binding_matches_session(session_doc, leg)
            if proof is False:
                return False
            current |= proof is True
    return current


def recover_owned_order_executions(
    engine: Any,
    worker_state: Any,
    *,
    symbol: str,
    session_doc: dict[str, Any],
    observation: dict[str, Any],
    executor: Any | None,
    ownership: dict[str, Any],
) -> dict[str, Any]:
    """
    GET /v5/execution/list for one owned order; ingest via ExecutionMergeBook + ledger apply.
    tg18 gap fix: entry market fills never used exit-only REST ingest paths.
    """
    t0 = time.monotonic()
    live_sid = str(session_doc.get("live_setup_id") or "")

    def _obs(phase: str, out: dict[str, Any], extra: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            from .hlm_execution_trace_obs_v1 import duration_ms, emit_accounting_recovery

            emit_accounting_recovery(
                phase=phase,
                symbol=symbol,
                live_setup_id=live_sid,
                order_id=observation.get("order_id"),
                order_link_id=observation.get("order_link_id"),
                trade_generation=session_doc.get("trade_generation"),
                duration_ms=duration_ms(t0),
                result={k: out.get(k) for k in ("ok", "skipped", "reason", "recovered") if k in out},
                **(extra or {}),
            )
        except Exception:
            pass
        return out

    try:
        from .hlm_execution_trace_obs_v1 import emit_accounting_recovery

        emit_accounting_recovery(
            phase="recovery_trigger",
            symbol=symbol,
            live_setup_id=live_sid,
            order_id=observation.get("order_id"),
            order_link_id=observation.get("order_link_id"),
            ownership=ownership.get("ownership"),
            trade_generation=session_doc.get("trade_generation"),
        )
    except Exception:
        pass
    if ownership.get("ownership") != "owned":
        return _obs("skipped", {"ok": False, "skipped": "not_owned"})
    deficit = accounting_deficit_for_owned_order(
        observation=observation,
        worker_state=worker_state,
        session_doc=session_doc,
    )
    try:
        from .hlm_execution_trace_obs_v1 import emit_accounting_recovery

        emit_accounting_recovery(
            phase="deficit_assessed",
            symbol=symbol,
            live_setup_id=live_sid,
            deficit=deficit,
            expected_cum_exec_qty=deficit.get("cum_exec_qty"),
            ledger_exec_qty=deficit.get("ledger_qty"),
            detected_deficit=deficit.get("deficit_qty"),
            needs_recovery=deficit.get("needs_recovery"),
            stale_generation=deficit.get("reason") == "stale_trade_generation",
        )
    except Exception:
        pass
    if not deficit.get("needs_recovery"):
        return _obs("skipped", {"ok": True, "skipped": deficit.get("reason"), "deficit": deficit}, {"deficit": deficit})
    sym = symbol.upper()
    oid = str(deficit["order_id"])
    tg = session_doc.get("trade_generation")
    key = _recovery_key(sym, oid, tg)
    now = time.monotonic()
    with _RECOVERY_LOCK:
        if key in _INFLIGHT:
            return _obs("inflight_suppressed", {"ok": True, "skipped": "recovery_inflight"})
        if _COOLDOWN_UNTIL.get(key, 0) > now:
            return _obs("cooldown", {"ok": True, "skipped": "recovery_cooldown"})
        _INFLIGHT.add(key)
    try:
        om = resolve_order_manager_for_accounting_recovery(executor)
        if om is None:
            return _obs("recovery_failed", {"ok": False, "reason": "execution_list_unavailable"})
        try:
            from .hlm_execution_trace_obs_v1 import emit_accounting_recovery

            emit_accounting_recovery(phase="rest_request_start", symbol=sym, order_id=oid, live_setup_id=live_sid)
        except Exception:
            pass
        rest_rows = _fetch_execution_pages(om, symbol=sym, order_id=oid)
        if not rest_rows:
            return _obs("recovery_failed", {"ok": False, "reason": "execution_list_empty", "order_id": oid})
        setups = engine.active_setups()
        applied: list[dict[str, Any]] = []
        seen = worker_state.merge_book.seen_exec_ids
        for row in rest_rows:
            if not _row_link_binds_requested_order(
                row, session_doc=session_doc, order_link_id=observation.get("order_link_id"), requested_oid=oid
            ):
                continue
            row_oid = str(row.get("orderId") or row.get("order_id") or "").strip()
            if not row_oid:
                row = {**row, "orderId": oid}
            if observation.get("position_idx") is not None and row.get("positionIdx") is None:
                row = {**row, "positionIdx": observation.get("position_idx")}
            ev = classify_raw_execution(row, source="full", seen_exec_ids=seen)
            if ev is None or ev.ignored_reason:
                try:
                    from .hlm_execution_trace_obs_v1 import emit_accounting_recovery

                    emit_accounting_recovery(
                        phase="per_execution",
                        symbol=sym,
                        exec_id=(row or {}).get("execId") or (row or {}).get("exec_id"),
                        ownership="ignored",
                        ignored_reason=getattr(ev, "ignored_reason", None) if ev is not None else "unclassified",
                    )
                except Exception:
                    pass
                continue
            owner = classify_event_ownership(
                order_link_id=ev.order_link_id or observation.get("order_link_id"),
                order_id=ev.order_id,
                symbol=ev.symbol or sym,
                active_setups=setups,
                session_doc=session_doc,
                position_idx=ev.position_idx,
                side=ev.side,
            )
            if owner.get("ownership") != "accepted":
                try:
                    from .hlm_execution_trace_obs_v1 import emit_accounting_recovery

                    emit_accounting_recovery(
                        phase="per_execution",
                        symbol=sym,
                        exec_id=ev.exec_id,
                        ownership=owner.get("ownership"),
                        ownership_reason=owner.get("reason"),
                        apply_result="skipped_unowned",
                    )
                except Exception:
                    pass
                continue
            status, merged = worker_state.merge_book.ingest_raw_execution(ev)
            reconcile_recovery_exec_state(worker_state, merged.exec_id, order_id=merged.order_id)
            apply_status = engine._try_apply(worker_state, merged, owner["action"], status)
            try:
                from .hlm_execution_trace_obs_v1 import emit_accounting_recovery

                emit_accounting_recovery(
                    phase="per_execution",
                    symbol=sym,
                    exec_id=merged.exec_id,
                    ownership="accepted",
                    merge_status=status,
                    apply_result=apply_status,
                    action=owner.get("action"),
                )
            except Exception:
                pass
            applied.append(
                {
                    "exec_id": merged.exec_id,
                    "order_id": merged.order_id,
                    "merge_status": status,
                    "apply_status": apply_status,
                    "action": owner.get("action"),
                }
            )
        with _RECOVERY_LOCK:
            _COOLDOWN_UNTIL[key] = time.monotonic() + _COOLDOWN_SEC
        still = accounting_deficit_for_owned_order(
            observation=observation, worker_state=worker_state, session_doc=session_doc
        )
        out = {
            "ok": True,
            "recovered": any(a.get("apply_status") == "applied" for a in applied),
            "order_id": oid,
            "rest_row_count": len(rest_rows),
            "applied": applied,
            "deficit_after": still,
        }
        retry = bool(still.get("needs_recovery"))
        return _obs(
            "recovery_completed" if not retry else "recovery_completed_deficit_remains",
            out,
            {"deficit_after": still, "retry_decision": retry, "applied_count": len(applied)},
        )
    except Exception as exc:
        logger.warning("execution recovery %s %s: %s", sym, oid, exc, exc_info=True)
        return _obs("recovery_failed", {"ok": False, "reason": str(exc)[:200]})
    finally:
        with _RECOVERY_LOCK:
            _INFLIGHT.discard(key)


def clear_recovery_cooldown_for_tests() -> None:
    with _RECOVERY_LOCK:
        _INFLIGHT.clear()
        _COOLDOWN_UNTIL.clear()