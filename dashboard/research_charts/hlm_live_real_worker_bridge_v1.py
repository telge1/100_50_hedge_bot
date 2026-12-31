"""Bridge Bybit execution WS → HlmWorkerEngine → REAL exit sync (reuse mock-tested chain)."""

from __future__ import annotations

import copy
import json
import os
import threading
import uuid
from collections import deque
from decimal import Decimal
from typing import Any

from .hlm_combined_be_v1 import compute_combined_be
from .hlm_live_entry_submit_v1 import entry_allows_dependent_orders
from .hlm_live_p6_real_gate_v1 import real_execution_armed
from .hlm_live_real_audit_v1 import append_audit_event
from .hlm_live_real_exit_sync_v1 import sync_dynamic_exits_to_real_exchange
from .hlm_live_real_session_v1 import real_session_active
from .hlm_live_real_store_v1 import (
    HlmSessionRevisionStaleError,
    load_real_session,
    persist_real_session_patch,
    save_real_session,
)
from .hlm_setup_actions_v1 import HEDGE_CLOSE_25
from .hlm_worker_engine_v1 import HlmWorkerEngine

_MESSAGE_QUEUE: deque[dict[str, Any]] | None = None
_LISTENER_LOCK = threading.Lock()
_LISTENER_STARTED = False


def _message_queue() -> deque[dict[str, Any]]:
    global _MESSAGE_QUEUE
    if _MESSAGE_QUEUE is None:
        try:
            from .hlm_autonomous_worker_v1 import MESSAGE_QUEUE as shared

            _MESSAGE_QUEUE = shared
        except Exception:
            _MESSAGE_QUEUE = deque(maxlen=2000)
    return _MESSAGE_QUEUE


def _register_worker_symbol(symbol: str, setup_id: str) -> None:
    import research_charts.hlm_setup_registry_v1 as reg

    data: dict[str, Any] = {}
    try:
        p = reg._registry_path()
        if p.is_file():
            data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, AttributeError):
        data = {}
    data[str(symbol).upper()] = setup_id.replace("-live", "")
    try:
        from .hlm_test_isolation_v1 import assert_hlm_state_write_allowed

        rpath = reg._registry_path()
        assert_hlm_state_write_allowed(rpath)
        rpath.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        pass


def _start_ws_listener_if_needed() -> None:
    """Delegate to P1HF-B singleton WS (no per-browser listener)."""
    global _LISTENER_STARTED
    if _LISTENER_STARTED:
        return
    if os.environ.get("HLM_LIVE_REAL_WORKER_LISTEN", "1").strip() != "1":
        return
    if not real_execution_armed():
        return
    with _LISTENER_LOCK:
        if _LISTENER_STARTED:
            return
        try:
            from .hlm_autonomous_worker_config_v1 import autonomous_worker_enabled
            from .hlm_autonomous_worker_v1 import start_autonomous_worker_background

            if autonomous_worker_enabled():
                start_autonomous_worker_background()
        except Exception:
            pass
        _LISTENER_STARTED = True


_STARTUP_AUTHORITY_GENERATIONS: dict[str, int | str] = {}


def _startup_authority_owner_key(symbol: str, setup_id: str) -> str:
    base = setup_id.replace("-live", "")
    return f"{symbol.upper()}:{base}"


def _sync_process_startup_authority_owner(
    *,
    symbol: str,
    live_setup_id: str,
    st: Any,
    tick_trade_generation: Any,
) -> None:
    """Carry startup-authority generation across per-tick engine instances (same process)."""
    if tick_trade_generation is None:
        return
    key = _startup_authority_owner_key(symbol, live_setup_id)
    stored = _STARTUP_AUTHORITY_GENERATIONS.get(key)
    if stored is not None and str(stored) != str(tick_trade_generation):
        del _STARTUP_AUTHORITY_GENERATIONS[key]
        stored = None
    if stored is not None and str(stored) == str(tick_trade_generation):
        if st.startup_authority_established_generation is None:
            st.startup_authority_established_generation = stored


def _record_process_startup_authority_owner(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: Any,
) -> None:
    if trade_generation is None:
        return
    key = _startup_authority_owner_key(symbol, live_setup_id)
    _STARTUP_AUTHORITY_GENERATIONS[key] = trade_generation


def get_engine(*, symbol: str, setup_id: str) -> HlmWorkerEngine:
    engine = HlmWorkerEngine()
    engine._require_full = True
    base = setup_id.replace("-live", "")
    _register_worker_symbol(symbol, base)
    engine.ensure_setup(symbol.upper(), base)
    return engine


def _exit_legs_from_session(symbol: str, live_setup_id: str) -> dict[str, Any]:
    doc = load_real_session(symbol, live_setup_id) or {}
    return dict(doc.get("exit_legs") or {})


def _persist_exit_legs(symbol: str, live_setup_id: str, legs: dict[str, Any]) -> None:
    persist_real_session_patch(symbol, live_setup_id, {"exit_legs": legs})


def _try_publish_dashboard_state_after_persist(
    symbol: str,
    live_setup_id: str,
    *,
    reason: str,
    session_doc: dict[str, Any] | None = None,
) -> None:
    try:
        from .hlm_dashboard_state_events_v1 import publish_confirmed_hlm_dashboard_state_after_persist

        publish_confirmed_hlm_dashboard_state_after_persist(
            symbol,
            live_setup_id,
            reason=reason,
            session_doc=session_doc,
            persist_succeeded=True,
        )
    except Exception:
        pass


_P1HFG_WORKER_OWNED_SESSION_KEYS: tuple[str, ...] = (
    "position_authority",
    "hedge_lifecycle_p1hfg",
    "hedge_close_25_fill_confirmed",
    "hedge_close_25_fill_confirmed_generation",
    "hlm_main_state",
    "hlm_order_substates",
    "hlm_state_snapshot_meta",
    "pending_intent",
    "confirmed_position_snapshot",
    "opening_writes_blocked",
    "order_map",
    "partial_tp_fill_history",
    "execution_accounting_pending",
    "execution_accounting_recovery_recommended",
    "exchange_lifecycle_confirmations",
    "dynamic_exits_armed",
)


def _snapshot_worker_owned_session_fields(session_doc: dict[str, Any]) -> dict[str, Any]:
    return {k: copy.deepcopy(session_doc[k]) for k in _P1HFG_WORKER_OWNED_SESSION_KEYS if k in session_doc}


_WS_INGEST_SESSION_OWNED_KEYS: tuple[str, ...] = (
    *_P1HFG_WORKER_OWNED_SESSION_KEYS,
    "order_authority",
)

_CLOSURE_SESSION_OWNED_KEYS: tuple[str, ...] = (
    *_WS_INGEST_SESSION_OWNED_KEYS,
    "exit_legs",
    "manual_exit_overrides",
    "manual_exit_override_meta",
    "applied_exit_revision",
)


def _session_owned_field_patch(
    before: dict[str, Any],
    after: dict[str, Any],
    keys: tuple[str, ...],
    *,
    unset_removed: bool = False,
) -> dict[str, Any]:
    from .hlm_live_real_store_v1 import SESSION_PATCH_UNSET

    patch: dict[str, Any] = {}
    for key in keys:
        if key not in after and key not in before:
            continue
        if key not in after:
            if unset_removed and key in before:
                patch[key] = SESSION_PATCH_UNSET
            continue
        if after.get(key) != before.get(key):
            patch[key] = after[key]
    return patch


def _snapshot_session_owned_fields(
    session_doc: dict[str, Any],
    keys: tuple[str, ...],
) -> dict[str, Any]:
    return {k: copy.deepcopy(session_doc[k]) for k in keys if k in session_doc}


def _persist_owned_session_field_delta(
    symbol: str,
    live_setup_id: str,
    *,
    before: dict[str, Any],
    after: dict[str, Any],
    keys: tuple[str, ...],
    unset_removed: bool = False,
    extra_patch: dict[str, Any] | None = None,
) -> None:
    patch = _session_owned_field_patch(before, after, keys, unset_removed=unset_removed)
    if extra_patch:
        patch.update(extra_patch)
    if not patch:
        return
    if not any(key in patch for key in _LIFECYCLE_PERSIST_KEYS):
        persist_real_session_patch(symbol, live_setup_id, patch)
        return
    from .hlm_live_real_store_v1 import merge_session_doc_patch, mutate_real_session

    def apply_delta(doc: dict[str, Any]) -> None:
        # A concurrent change to one binding invalidates this snapshot's
        # derived substates/flags, not the unrelated position/exit updates.
        binding_keys = tuple(k for k in _LIFECYCLE_PERSIST_KEYS if k != "execution_accounting_pending")
        binding_unchanged = all(doc.get(key) == before.get(key) for key in binding_keys)
        selected = {k: v for k, v in patch.items() if k not in _LIFECYCLE_PERSIST_KEYS}
        if binding_unchanged:
            selected.update((k, patch[k]) for k in binding_keys if k in patch)
            # Ordinary tick deltas can add requests, not remove them.
            pending_before = before.get("execution_accounting_pending") or {}
            added = {
                key: value for key, value in (after.get("execution_accounting_pending") or {}).items()
                if value and not pending_before.get(key)
            }
            if added:
                selected["execution_accounting_pending"] = {
                    **(doc.get("execution_accounting_pending") or {}), **added
                }
        else:
            # The submit path can persist its own confirmed binding
            # before the worker commits the associated state transition.
            old_lc = before.get("hedge_lifecycle_p1hfg") or {}
            disk_lc = doc.get("hedge_lifecycle_p1hfg") or {}
            new_lc = after.get("hedge_lifecycle_p1hfg") or {}

            oid = new_lc.get("hedge_order_id")
            link = new_lc.get("hedge_order_link_id")

            old_map = before.get("order_map") or {}
            disk_map = doc.get("order_map") or {}

            added_refs = set(disk_map) - set(old_map)

            expected_lc = dict(old_lc)
            expected_lc.update(
                hedge_order_id=oid,
                hedge_order_link_id=link,
            )

            if (
                oid and link
                and after.get("trade_generation") is not None
                and doc.get("trade_generation") == after.get("trade_generation")
                and old_lc.get("hedge_state") == "HEDGE_PREPARED"
                and new_lc.get("hedge_state") == "HEDGE_PENDING_TRIGGER"
                and disk_lc == expected_lc
                and not old_lc.get("hedge_order_id")
                and not old_lc.get("hedge_order_link_id")
                and len(added_refs) == 1
                and all(disk_map.get(k) == v for k, v in old_map.items())
                and all(
                    doc.get(k) == before.get(k)
                    for k in binding_keys
                    if k not in ("order_map", "hedge_lifecycle_p1hfg")
                )
            ):
                row = disk_map[next(iter(added_refs))]
                if (
                    isinstance(row, dict)
                    and row.get("hedge_action") == "hedge_open_50"
                    and row.get("order_id") == oid
                    and row.get("order_link_id") == link
                ):
                    selected["hedge_lifecycle_p1hfg"] = {
                        **disk_lc,
                        "hedge_state": "HEDGE_PENDING_TRIGGER",
                    }
        merge_session_doc_patch(doc, selected)

    mutate_real_session(symbol, live_setup_id, apply_delta)


def _worker_owned_session_patch(
    before: dict[str, Any],
    after: dict[str, Any],
) -> dict[str, Any]:
    return _session_owned_field_patch(before, after, _P1HFG_WORKER_OWNED_SESSION_KEYS)


def _snapshot_ws_ingest_owned_fields(session_doc: dict[str, Any]) -> dict[str, Any]:
    return {
        k: copy.deepcopy(session_doc[k])
        for k in _WS_INGEST_SESSION_OWNED_KEYS
        if k in session_doc
    }


def _ws_ingest_result_row_owned(row: dict[str, Any]) -> bool:
    own = row.get("ownership")
    if own == "owned":
        return True
    return isinstance(own, dict) and own.get("ownership") == "owned"


def _replay_ws_ingest_results_onto_session(
    session_doc: dict[str, Any],
    results: list[dict[str, Any]],
    *,
    symbol: str,
    live_setup_id: str,
) -> None:
    """Reapply WS order-ingest mutations onto a session doc (field-selective persist source)."""
    from .hlm_native_exit_order_binding_v1 import maybe_bind_native_exit_order_observation
    from .hlm_order_authority_integration_v1 import apply_owned_order_to_session, resolve_order_ownership

    sym = symbol.upper()
    for row in results:
        obs = row.get("observation")
        if not isinstance(obs, dict):
            continue
        obs_sym = str(obs.get("symbol") or row.get("symbol") or sym).upper()
        if obs_sym != sym:
            continue
        session_patch = row.get("session_patch") or {}
        native_bind = row.get("native_exit_bind") or {}
        if not _ws_ingest_result_row_owned(row) and not session_patch.get("ok") and not native_bind.get("bound"):
            continue
        maybe_bind_native_exit_order_observation(session_doc, obs, raw_row=None)
        ownership = resolve_order_ownership(obs, session_doc=session_doc)
        if ownership.get("ownership") != "owned":
            continue
        if session_patch.get("ok") or native_bind.get("bound"):
            apply_owned_order_to_session(session_doc, observation=obs, ownership=ownership)


def _persist_ws_ingest_session_delta(
    symbol: str,
    live_setup_id: str,
    results: list[dict[str, Any]],
) -> dict[str, Any]:
    from .hlm_live_real_store_v1 import merge_session_doc_patch, mutate_real_session

    def apply_observations(doc: dict[str, Any]) -> None:
        after = copy.deepcopy(doc)
        _replay_ws_ingest_results_onto_session(after, results, symbol=symbol, live_setup_id=live_setup_id)
        merge_session_doc_patch(
            doc, _session_owned_field_patch(doc, after, _WS_INGEST_SESSION_OWNED_KEYS)
        )

    return mutate_real_session(symbol, live_setup_id, apply_observations)


def _persist_exit_legs_and_applied_revision(
    symbol: str,
    live_setup_id: str,
    *,
    session_doc: dict[str, Any],
    legs: dict[str, Any] | None = None,
) -> None:
    """Persist confirmed exit legs and/or applied revision without rewriting the session document."""
    patch: dict[str, Any] = {}
    if legs is not None:
        patch["exit_legs"] = legs
    rev = session_doc.get("applied_exit_revision")
    if rev:
        patch["applied_exit_revision"] = rev
    if not patch:
        return
    try:
        persist_real_session_patch(symbol, live_setup_id, patch)
    except HlmSessionRevisionStaleError:
        return
    merged = dict(session_doc)
    if legs is not None:
        merged["exit_legs"] = legs
    _try_publish_dashboard_state_after_persist(
        symbol,
        live_setup_id,
        reason="worker_exit_legs_persist",
        session_doc=merged,
    )


def _drain_message_queue_for_symbol(
    q: deque[dict[str, Any]],
    *,
    symbol: str,
    engine: HlmWorkerEngine,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Drain owned-symbol messages only; leave other setups' rows on the deque."""
    from .hlm_v2_ws_rest_confirmation_bridge_v1 import CONFIRMATION_WS_TOPICS
    from .hlm_ws_private_ingestion_wake_v1 import is_private_ingestion_topic, private_ws_message_symbol

    sym = symbol.upper()
    results: list[dict[str, Any]] = []
    deferred: list[dict[str, Any]] = []
    confirmation_ws: list[dict[str, Any]] = []
    while q:
        msg = q.popleft()
        if not is_private_ingestion_topic(msg):
            deferred.append(msg)
            continue
        msg_sym = private_ws_message_symbol(msg)
        if msg_sym and msg_sym != sym:
            deferred.append(msg)
            continue
        if str(msg.get("topic") or "") in CONFIRMATION_WS_TOPICS:
            confirmation_ws.append(msg)
        batch = engine.ingest_ws_message(msg)
        results.extend(batch)
    for msg in deferred:
        q.append(msg)
    return results, deferred, confirmation_ws


def emit_worker_tick_outcome_trace(
    *,
    symbol: str,
    live_setup_id: str,
    worker_tick_id: str,
    trade_generation: Any,
    session_persist_diagnostics: dict[str, Any],
    startup_authority_diagnostics: dict[str, Any],
) -> None:
    try:
        from .hlm_execution_trace_v1 import trace_emit

        tg: int | None = None
        if trade_generation is not None:
            try:
                tg = int(trade_generation)
            except (TypeError, ValueError):
                tg = None
        trace_emit(
            stage="worker",
            event_type="worker_tick_outcome",
            payload={
                "worker_tick_id": worker_tick_id,
                "session_persist_diagnostics": session_persist_diagnostics,
                "startup_authority_diagnostics": startup_authority_diagnostics,
            },
            symbol=symbol,
            live_setup_id=live_setup_id,
            trade_generation=tg,
        )
    except Exception:
        pass


def emit_ws_ingest_only_complete_trace(
    *,
    symbol: str,
    live_setup_id: str,
    worker_tick_id: str,
    trade_generation: Any,
    results_count: int,
    applied_execution_ids: list[str],
    lifecycle_followup: bool,
    session_persist_diagnostics: dict[str, Any],
    startup_authority_diagnostics: dict[str, Any],
) -> None:
    try:
        from .hlm_execution_trace_v1 import trace_emit

        tg: int | None = None
        if trade_generation is not None:
            try:
                tg = int(trade_generation)
            except (TypeError, ValueError):
                tg = None
        trace_emit(
            stage="worker",
            event_type="ws_ingest_only_complete",
            payload={
                "worker_tick_id": worker_tick_id,
                "results_count": results_count,
                "applied_execution_ids": list(applied_execution_ids),
                "lifecycle_followup": lifecycle_followup,
                "session_persist_diagnostics": session_persist_diagnostics,
                "startup_authority_diagnostics": startup_authority_diagnostics,
            },
            symbol=symbol,
            live_setup_id=live_setup_id,
            trade_generation=tg,
        )
    except Exception:
        pass



_LIFECYCLE_PERSIST_KEYS = (
    "execution_accounting_pending",
    "exchange_lifecycle_confirmations",
    "execution_accounting_recovery_recommended",
    "hedge_lifecycle_p1hfg",
    "order_map",
    "hedge_close_25_fill_confirmed",
    "hedge_close_25_fill_confirmed_generation",
)


def _persist_pending_lifecycle_outcomes(
    symbol: str,
    live_setup_id: str,
    *,
    outcomes: list[dict[str, Any]],
    confirmations_before: dict[str, Any],
    session_after: dict[str, Any],
    worker_state: Any | None = None,
) -> bool:
    """Targeted pending removal inside the existing mutate_real_session transaction.

    Uses the document loaded under lock and verifies symbol/setup/generation,
    the pending action and the current order/confirmation bindings against the
    completed booking. Only a still-matching result is adopted (its substate
    fields only); a replaced binding of the same generation is preserved.
    No tick-diff UNSET; concurrent foreign entries survive.
    """
    processed = [o for o in outcomes if o.get("ok") and o.get("confirmation_key") and o.get("order_id")]
    if not processed:
        return False
    from .hlm_live_real_store_v1 import mutate_real_session

    tick_tg = session_after.get("trade_generation")
    bound_key_by_confirmation = {
        "hedge_close_25": "tp_order_id",
        "re_hedge_50": "rehedge_order_id",
        "hedge_close_rest": "close_rest_order_id",
        "hedge_open_50": "hedge_order_id",
    }
    hedge_row_by_confirmation = {
        "hedge_close_25": "hedge_close_25",
        "re_hedge_50": "re_hedge_50",
        "hedge_close_rest": "hedge_close_rest",
        "hedge_open_50": "hedge_open_50",
    }
    substate_fields_by_confirmation = {
        "hedge_close_25": ("tp_state", "first_tp_done"),
        "re_hedge_50": ("rehedge_state",),
        "hedge_close_rest": ("close_rest_state", "close_rest_done"),
        "hedge_open_50": ("hedge_state",),
    }

    persisted = False

    def _mut(doc: dict[str, Any]) -> None:
        nonlocal persisted
        tg = doc.get("trade_generation")
        if (
            tg is None or str(tg) != str(tick_tg)
            or doc.get("live_setup_id") != live_setup_id
            or str(doc.get("symbol") or "").upper() != symbol.upper()
        ):
            return
        pending = dict(doc.get("execution_accounting_pending") or {})
        elc = dict(doc.get("exchange_lifecycle_confirmations") or {})
        cur_lc = dict(doc.get("hedge_lifecycle_p1hfg") or {}) if isinstance(doc.get("hedge_lifecycle_p1hfg"), dict) else {}
        after_lc = session_after.get("hedge_lifecycle_p1hfg") or {}
        cur_omap = dict(doc.get("order_map") or {})
        after_omap = session_after.get("order_map") or {}
        after_elc_root = session_after.get("exchange_lifecycle_confirmations") or {}
        for outcome in processed:
            key = str(outcome.get("confirmation_key") or "")
            oid = str(outcome.get("order_id") or "").strip()
            after_elc = after_elc_root.get(key) or {}
            if str(after_elc.get("order_id") or "") != oid:
                continue
            cur_elc = dict(elc.get(key) or {})
            if cur_elc != (confirmations_before.get(key) or {}) and cur_elc != after_elc:
                continue
            bound_key = bound_key_by_confirmation.get(key)
            cur_bound = ""
            if bound_key and oid:
                cur_bound = str(cur_lc.get(bound_key) or "").strip()
                if cur_bound and cur_bound != oid:
                    continue
            hedge_row = hedge_row_by_confirmation.get(key)
            refs = [
                ref for ref, row in after_omap.items()
                if isinstance(row, dict) and row.get("hedge_action") == hedge_row
                and str(row.get("order_id") or "") == oid
            ]
            if any(
                not isinstance(cur_omap.get(ref), dict)
                or str(cur_omap[ref].get("order_id") or "") != oid
                or cur_omap[ref].get("order_link_id") != after_omap[ref].get("order_link_id")
                or cur_omap[ref].get("trade_generation") != after_omap[ref].get("trade_generation")
                or cur_omap[ref].get("generation") != after_omap[ref].get("generation")
                for ref in refs
            ):
                continue
            if not refs and cur_bound != oid and str(cur_elc.get("order_id") or "") != oid:
                continue
            if outcome.get("accounting_complete", True):
                pending.pop(key, None)
            elif (session_after.get("execution_accounting_pending") or {}).get(key):
                pending[key] = True
            elc[key] = copy.deepcopy(after_elc)
            for field in substate_fields_by_confirmation.get(key, ()):
                if field in after_lc:
                    cur_lc[field] = copy.deepcopy(after_lc[field])
            for ref in refs:
                for field in ("exchange_status", "is_filled"):
                    if field in after_omap[ref]:
                        cur_omap[ref] = {**cur_omap[ref], field: after_omap[ref][field]}
            if key == "hedge_close_25":
                for field in ("hedge_close_25_fill_confirmed", "hedge_close_25_fill_confirmed_generation"):
                    if field in session_after:
                        doc[field] = session_after[field]
            persisted = True
        if not persisted:
            return
        if pending:
            doc["execution_accounting_pending"] = pending
        else:
            doc.pop("execution_accounting_pending", None)
        doc["exchange_lifecycle_confirmations"] = elc
        if cur_lc:
            doc["hedge_lifecycle_p1hfg"] = cur_lc
        if cur_omap:
            doc["order_map"] = cur_omap
        if any(pending.values()) or session_after.get("execution_accounting_recovery_recommended"):
            doc["execution_accounting_recovery_recommended"] = True
        else:
            from .hlm_execution_accounting_gate_convergence_v1 import (
                reconcile_execution_accounting_recovery_gate,
            )

            reconcile_execution_accounting_recovery_gate(
                doc,
                worker_state=worker_state,
                symbol=symbol,
            )

    current = mutate_real_session(symbol, live_setup_id, _mut)
    for key in _LIFECYCLE_PERSIST_KEYS:
        if key in current:
            session_after[key] = copy.deepcopy(current[key])
        else:
            session_after.pop(key, None)
    return persisted


def process_real_worker_tick(
    *,
    symbol: str,
    live_setup_id: str,
    setup_id: str,
    executor: Any | None = None,
    observe_only: bool | None = None,
    open_orders: list[dict[str, Any]] | None = None,
    hedge_dispatch_only: bool = False,
    ws_ingest_only: bool = False,
    confirmed_long_qty: Decimal | None = None,
    confirmed_short_qty: Decimal | None = None,
    worker_position_long_qty: Decimal | None = None,
    worker_position_short_qty: Decimal | None = None,
) -> dict[str, Any]:
    """Drain WS queue → worker → accounting → dynamic exits (when armed)."""
    if observe_only is None:
        try:
            from .hlm_autonomous_worker_config_v1 import autonomous_observe_only

            observe_only = autonomous_observe_only()
        except Exception:
            observe_only = False
    sym = symbol.upper()
    base = setup_id.replace("-live", "")
    worker_pa_economic_writes_blocked = False
    sess_doc = load_real_session(sym, live_setup_id) or {}
    from .hlm_live_real_clean_start_v1 import worker_sync_marker_blocks_dependent

    if worker_sync_marker_blocks_dependent(sess_doc, symbol=sym, live_setup_id=live_setup_id):
        return {
            "ok": False,
            "blocked": True,
            "reason": "clean_start_worker_sync_unresolved",
            "actual_exchange_writes": 0,
            "worker_skipped_dependent": True,
        }
    tick_id = f"tick-{uuid.uuid4().hex[:16]}"
    try:
        from .hlm_execution_trace_v1 import bind_trace_context, execution_trace_mode, trace_emit

        bind_trace_context(symbol=sym, live_setup_id=live_setup_id, worker_tick_id=tick_id)
        tick_payload: dict[str, Any] = {
            "setup_id": setup_id,
            "hedge_dispatch_only": hedge_dispatch_only,
            "ws_ingest_only": ws_ingest_only,
            "observe_only": observe_only,
            "worker_tick_id": tick_id,
        }
        if execution_trace_mode() == "FULL":
            tick_payload["worker_position_long_qty"] = (
                format(worker_position_long_qty, "f") if worker_position_long_qty is not None else None
            )
            tick_payload["worker_position_short_qty"] = (
                format(worker_position_short_qty, "f") if worker_position_short_qty is not None else None
            )
            tick_payload["confirmed_long_qty"] = (
                format(confirmed_long_qty, "f") if confirmed_long_qty is not None else None
            )
        trace_emit(stage="worker", event_type="worker_tick", payload=tick_payload)
    except Exception:
        pass
    from .hlm_flat_accounting_recovery_v1 import maybe_finalize_flat_accounting_recovery_at_worker_tick

    accounting_fin = maybe_finalize_flat_accounting_recovery_at_worker_tick(
        symbol=sym,
        live_setup_id=live_setup_id,
        executor=executor,
        session_doc=sess_doc,
    )
    if accounting_fin:
        sess_doc = load_real_session(sym, live_setup_id) or sess_doc
        if accounting_fin.get("finalized"):
            _try_publish_dashboard_state_after_persist(
                sym,
                live_setup_id,
                reason="worker_flat_accounting_recovery_finalized",
                session_doc=sess_doc,
            )
        if accounting_fin.get("finalized") or accounting_fin.get("accounting_recovery_pending"):
            return {
                "ok": True,
                "flat_accounting_recovery": accounting_fin,
                "actual_exchange_writes": 0,
                "worker_skipped_dependent": not accounting_fin.get("finalized"),
            }
    if not real_session_active(sym, live_setup_id):
        return {"ok": False, "reason": "no_real_session", "actual_exchange_writes": 0}
    _start_ws_listener_if_needed()
    engine = get_engine(symbol=sym, setup_id=live_setup_id)
    st = engine.ensure_setup(sym, base)
    sess_doc = load_real_session(sym, live_setup_id) or sess_doc
    from .hlm_worker_engine_v1 import (
        ensure_worker_accounting_matches_session,
        maybe_correct_phantom_worker_short,
    )

    ensure_worker_accounting_matches_session(
        engine, st, sess_doc, executor=executor
    )
    maybe_correct_phantom_worker_short(engine, st, sess_doc, executor=executor)
    from hlm.reconciliation.worker_dependent_evidence import (
        _safe_state_revision,
        clear_worker_setup_pa_persist_latch,
        safe_rest_confirmation_seq,
        set_worker_setup_pa_persist_latch,
        worker_setup_pa_persist_latched,
    )

    tick_pre_failure_baseline_revision = _safe_state_revision(sess_doc)
    tick_pre_failure_baseline_confirmation_seq = safe_rest_confirmation_seq(sess_doc)
    tick_trade_generation = sess_doc.get("trade_generation")
    tick_worker_owned_baseline = _snapshot_session_owned_fields(sess_doc, _WS_INGEST_SESSION_OWNED_KEYS)
    _sync_process_startup_authority_owner(
        symbol=sym,
        live_setup_id=live_setup_id,
        st=st,
        tick_trade_generation=tick_trade_generation,
    )
    try:
        from hlm.observability import ObservabilityContext, bind_observability_context

        _tg_obs = None
        if tick_trade_generation is not None:
            try:
                _tg_obs = int(tick_trade_generation)
            except (TypeError, ValueError):
                _tg_obs = None
        bind_observability_context(
            ObservabilityContext(
                symbol=sym,
                live_setup_id=live_setup_id,
                trade_generation=_tg_obs,
                correlation_id=tick_id,
            )
        )
    except Exception:
        pass
    from .hlm_direction_config_v1 import established_session_primary_side

    is_short_primary = established_session_primary_side(sess_doc) == 'short'
    confirmed_primary_qty = confirmed_short_qty if is_short_primary else confirmed_long_qty
    entry_confirmed_priority_hedge = (
        hedge_dispatch_only
        and confirmed_primary_qty is not None
        and confirmed_primary_qty > 0
    )
    if worker_setup_pa_persist_latched(st, trade_generation=tick_trade_generation):
        from .hlm_position_authority_integration_v1 import block_worker_dependent_position_evidence

        block_worker_dependent_position_evidence(sess_doc)
    results: list[dict[str, Any]] = []
    confirmation_ws_messages: list[dict[str, Any]] = []
    q = _message_queue()
    session_persist_required = False
    if ws_ingest_only:
        results, _deferred, confirmation_ws_messages = _drain_message_queue_for_symbol(q, symbol=sym, engine=engine)
        session_persist_required = any(
            r.get("ownership") == "owned" and (r.get("session_patch") or {}).get("ok") for r in results
        ) or any((r.get("native_exit_bind") or {}).get("bound") for r in results)
    else:
        from .hlm_v2_ws_rest_confirmation_bridge_v1 import CONFIRMATION_WS_TOPICS

        while q:
            msg = q.popleft()
            if str(msg.get("topic") or "") in CONFIRMATION_WS_TOPICS:
                confirmation_ws_messages.append(msg)
            batch = engine.ingest_ws_message(msg)
            results.extend(batch)
            if any(
                r.get("ownership") == "owned" and (r.get("session_patch") or {}).get("ok") for r in batch
            ) or any((r.get("native_exit_bind") or {}).get("bound") for r in batch):
                session_persist_required = True
    if session_persist_required:
        try:
            ws_current = _persist_ws_ingest_session_delta(sym, live_setup_id, results)
            if str(ws_current.get("trade_generation")) == str(tick_trade_generation):
                for key in ("order_authority", *_LIFECYCLE_PERSIST_KEYS):
                    if key in ws_current:
                        sess_doc[key] = copy.deepcopy(ws_current[key])
                    else:
                        sess_doc.pop(key, None)
        except HlmSessionRevisionStaleError:
            pass
    flat_late = None
    from hlm.reconciliation.worker_dependent_evidence import pa_persist_failure_row_applies_to_session

    owned_pa_persist_failures = [
        row
        for row in results
        if pa_persist_failure_row_applies_to_session(
            row,
            symbol=sym,
            live_setup_id=live_setup_id,
            session_doc=sess_doc,
        )
    ]
    worker_pa_economic_writes_blocked = bool(owned_pa_persist_failures)
    if worker_pa_economic_writes_blocked:
        from .hlm_live_real_store_v1 import SESSION_PATCH_UNSET, mutate_real_session
        from .hlm_position_authority_integration_v1 import (
            block_worker_dependent_position_evidence,
            merge_pa_persist_failure_block_onto_disk_doc,
        )
        from .hlm_worker_execution_fault_v1 import record_worker_execution_fault

        block_worker_dependent_position_evidence(sess_doc)
        err = next(
            (
                str(row.get("position_authority_persist_error") or "")
                for row in owned_pa_persist_failures
            ),
            "position_authority_session_persist_failed",
        )
        set_worker_setup_pa_persist_latch(st, trade_generation=sess_doc.get("trade_generation"))
        record_worker_execution_fault(
            symbol=sym,
            live_setup_id=live_setup_id,
            stage="position_authority_persist",
            error_type="RealSessionPersistError",
            message=err,
            extra={
                "trade_generation": sess_doc.get("trade_generation"),
                "pre_failure_baseline_revision": tick_pre_failure_baseline_revision,
                "pre_failure_baseline_confirmation_seq": tick_pre_failure_baseline_confirmation_seq,
            },
        )
        baseline_rev = tick_pre_failure_baseline_revision
        baseline_confirmation_seq = tick_pre_failure_baseline_confirmation_seq
        durable_block_applied = False

        def _apply_pa_failure_block(doc: dict[str, Any]) -> None:
            nonlocal durable_block_applied
            durable_block_applied = merge_pa_persist_failure_block_onto_disk_doc(
                doc,
                session_doc=sess_doc,
                session_patch_unset=SESSION_PATCH_UNSET,
                pre_failure_baseline_revision=baseline_rev,
                pre_failure_baseline_confirmation_seq=baseline_confirmation_seq,
            )

        try:
            mutate_real_session(sym, live_setup_id, _apply_pa_failure_block)
        except HlmSessionRevisionStaleError:
            pass
        if not durable_block_applied:
            record_worker_execution_fault(
                symbol=sym,
                live_setup_id=live_setup_id,
                stage="position_authority_persist_durable_block",
                error_type="RealSessionPersistError",
                message="pa_persist_durable_block_not_applied",
                extra={
                    "trade_generation": sess_doc.get("trade_generation"),
                    "pre_failure_baseline_confirmation_seq": baseline_confirmation_seq,
                },
            )

    if not ws_ingest_only:
        from .hlm_live_flat_position_reconcile_v1 import maybe_flat_reconcile_at_worker_tick

        flat_late = maybe_flat_reconcile_at_worker_tick(
            symbol=sym,
            live_setup_id=live_setup_id,
            executor=executor,
            session_doc=sess_doc,
            worker_state=st,
        )
        if flat_late and flat_late.get("released"):
            persisted_flat = load_real_session(sym, live_setup_id) or {}
            _try_publish_dashboard_state_after_persist(
                sym,
                live_setup_id,
                reason="worker_flat_position_released",
                session_doc=persisted_flat,
            )
            return {
                "ok": True,
                "flat_position_reconcile": flat_late,
                "actual_exchange_writes": 0,
                "worker_skipped_dependent": True,
            }
    for row in results:
        if row.get("ownership") != "owned" or not row.get("observation"):
            continue
        from .hlm_order_priority_wake_v1 import priority_wake_hint_from_order_result
        from .hlm_worker_execution_accounting_recovery_v1 import recover_owned_order_executions

        own = {
            "ownership": row.get("ownership"),
            "action": row.get("action"),
            "live_setup_id": live_setup_id,
            "symbol": sym,
        }
        rec = recover_owned_order_executions(
            engine,
            st,
            symbol=sym,
            session_doc=sess_doc,
            observation=row["observation"],
            executor=executor,
            ownership=own,
        )
        if rec.get("recovered"):
            for item in rec.get("applied") or []:
                if item.get("apply_status") == "applied":
                    results.append(
                        {
                            "topic": "execution.linear",
                            "status": "applied",
                            "exec_id": item.get("exec_id"),
                            "order_id": item.get("order_id"),
                            "applied": "applied",
                            "source": "rest_execution_recovery",
                        }
                    )
        hint = priority_wake_hint_from_order_result(row, session_doc=sess_doc)
        if hint:
            try:
                from .hlm_autonomous_worker_v1 import schedule_order_lifecycle_wake

                schedule_order_lifecycle_wake(hint)
            except Exception:
                pass
    from .hlm_central_post_fill_reconcile_v1 import (
        accounting_for_order_functions,
        collect_newly_applied_execution_applies,
        collect_newly_applied_execution_ids,
        confirmed_snapshot,
        dependent_position_writes_blocked,
        durable_pa_persist_failure_blocks_worker_economics,
        fresh_positions_from_confirmed_snapshot,
        reconcile_after_worker_fills,
        worker_position_economics_blocked,
    )
    from hlm.reconciliation.worker_dependent_evidence import PA_PERSIST_FAILURE_REASON
    from .hlm_worker_execution_fault_v1 import unresolved_pa_persist_fault_for_setup

    unresolved_pa_persist_fault = unresolved_pa_persist_fault_for_setup(
        live_setup_id=live_setup_id,
        trade_generation=tick_trade_generation,
    ) is not None

    startup_authority_pending = not st.has_startup_authority(tick_trade_generation)

    pa_economics_latched = (
        worker_pa_economic_writes_blocked
        or durable_pa_persist_failure_blocks_worker_economics(
            sess_doc,
            unresolved_pa_persist_fault=unresolved_pa_persist_fault,
        )
        or worker_setup_pa_persist_latched(st, trade_generation=tick_trade_generation)
        or unresolved_pa_persist_fault
    )

    applied_exec_ids = collect_newly_applied_execution_ids(results)
    applied_fill_orders = collect_newly_applied_execution_applies(results)
    ws_position_hint = None
    for row in reversed(results):
        if row.get("positionIdx") is not None and row.get("symbol"):
            leg = "long" if int(row.get("positionIdx") or 0) == 1 else "short"
            from .hlm_position_authority_integration_v1 import ws_position_leg_hint

            ws_position_hint = ws_position_leg_hint(
                leg=leg,
                qty=None,
                explicit_zero=False,
                source="worker_ws_position_event",
            )
            break
    _entry_snap = sess_doc.get("confirmed_position_snapshot")
    _entry_snap_ledger_rev = _entry_snap.get("ledger_revision") if isinstance(_entry_snap, dict) else None
    _current_ledger_rev = st.accounting.ledger_revision if st.accounting else None
    durable_pa_persist_failure = durable_pa_persist_failure_blocks_worker_economics(sess_doc)
    block_snapshot_current = (
        startup_authority_pending
        or unresolved_pa_persist_fault
        or pa_economics_latched
        or durable_pa_persist_failure
    )
    reconcile_trace_diagnostics = {
        "startup_authority_pending": startup_authority_pending,
        "unresolved_pa_persist_fault": unresolved_pa_persist_fault,
        "pa_economics_latched": pa_economics_latched,
        "durable_pa_persist_failure": durable_pa_persist_failure,
        "block_snapshot_current": block_snapshot_current,
        "entry_snapshot_status": _entry_snap.get("status") if isinstance(_entry_snap, dict) else None,
        "entry_snapshot_ledger_revision": _entry_snap_ledger_rev,
        "current_ledger_revision": _current_ledger_rev,
        "entry_snapshot_ledger_revision_matches": (
            _entry_snap_ledger_rev == _current_ledger_rev
            if _entry_snap_ledger_rev is not None and _current_ledger_rev is not None
            else False
        ),
        "new_execution_ids_count": len(applied_exec_ids),
        "new_execution_ids": list(applied_exec_ids),
    }
    post_fill_reconcile = reconcile_after_worker_fills(
        symbol=sym,
        live_setup_id=live_setup_id,
        session_doc=sess_doc,
        ledger=st.accounting,
        applied_execution_ids=applied_exec_ids,
        executor=executor,
        ws_position_hint=ws_position_hint,
        block_snapshot_current=block_snapshot_current,
        reconcile_trace_diagnostics=reconcile_trace_diagnostics,
    )
    _pending_lifecycle = bool(
        isinstance(sess_doc.get("execution_accounting_pending"), dict)
        and any(sess_doc.get("execution_accounting_pending").values())
    )
    lifecycle_outcomes: list[dict[str, Any]] = []
    confirmations_before = copy.deepcopy(sess_doc.get("exchange_lifecycle_confirmations") or {})
    if applied_exec_ids or _pending_lifecycle:
        from .hlm_order_exchange_lifecycle_integration_v1 import (
            apply_worker_applied_fill_exchange_lifecycle,
        )

        try:
            lifecycle_outcomes = apply_worker_applied_fill_exchange_lifecycle(
                sess_doc,
                fills=list(st.fills or []),
                applied_execution_ids=applied_exec_ids,
                applied_fill_orders=applied_fill_orders,
            )
        except Exception as lifecycle_exc:
            from .hlm_worker_execution_fault_v1 import record_worker_execution_fault

            record_worker_execution_fault(
                symbol=sym,
                live_setup_id=live_setup_id,
                stage="apply_worker_applied_fill_exchange_lifecycle",
                error_type=type(lifecycle_exc).__name__,
                message=str(lifecycle_exc),
                extra={"trade_generation": sess_doc.get("trade_generation")},
            )
            sess_doc["execution_accounting_recovery_recommended"] = True
            lifecycle_outcomes = []
    manual_overrides_cleared_on_fill = False
    if post_fill_reconcile.get("confirmed") and applied_exec_ids:
        from .hlm_live_real_exit_lifecycle_v1 import (
            arm_dynamic_exits_on_session,
            clear_manual_overrides_on_confirmed_fill,
        )

        manual_overrides_cleared_on_fill = clear_manual_overrides_on_confirmed_fill(
            sess_doc, applied_execution_ids=applied_exec_ids
        )
        arm_dynamic_exits_on_session(sess_doc, fills=list(st.fills or []))
    else:
        from .hlm_live_real_exit_lifecycle_v1 import arm_dynamic_exits_on_session

        arm_dynamic_exits_on_session(sess_doc, fills=list(st.fills or []))
    if worker_pa_economic_writes_blocked:
        from .hlm_position_authority_integration_v1 import block_worker_dependent_position_evidence

        block_worker_dependent_position_evidence(sess_doc)
    pa_economics_recovered_durable = False
    session_durable_persist_ok = False
    session_persist_diagnostics: dict[str, Any] = {
        "persist_successful": False,
        "persist_not_required": True,
        "persist_failed": False,
        "stale_revision_conflict": False,
        "error_class": None,
    }
    startup_authority_diagnostics: dict[str, Any] = {
        "authority_before_tick": st.has_startup_authority(tick_trade_generation),
        "authority_after_tick": None,
        "startup_authority_marked": False,
        "startup_authority_pending_before_tick": startup_authority_pending,
        "startup_authority_pending_after_tick": None,
        "startup_authority_skipped": False,
        "skip_mark_reason": None,
        "trade_generation": tick_trade_generation,
        "economics_blocked": None,
    }

    def _record_session_persist_attempt() -> None:
        session_persist_diagnostics["persist_not_required"] = False

    def _record_session_persist_ok() -> None:
        session_persist_diagnostics["persist_successful"] = True
        session_persist_diagnostics["persist_failed"] = False
        session_persist_diagnostics["stale_revision_conflict"] = False
        session_persist_diagnostics["error_class"] = None

    def _record_session_persist_stale() -> None:
        session_persist_diagnostics["persist_failed"] = True
        session_persist_diagnostics["stale_revision_conflict"] = True
        session_persist_diagnostics["error_class"] = "HlmSessionRevisionStaleError"

    def _record_session_persist_failed(exc: BaseException) -> None:
        session_persist_diagnostics["persist_failed"] = True
        session_persist_diagnostics["error_class"] = type(exc).__name__

    def _maybe_mark_startup_authority_after_durable_persist() -> None:
        if not session_durable_persist_ok:
            startup_authority_diagnostics["startup_authority_skipped"] = True
            startup_authority_diagnostics["skip_mark_reason"] = "session_durable_persist_not_ok"
            return
        if not post_fill_reconcile.get("confirmed"):
            startup_authority_diagnostics["startup_authority_skipped"] = True
            startup_authority_diagnostics["skip_mark_reason"] = "post_fill_reconcile_not_confirmed"
            return
        snap = confirmed_snapshot(sess_doc)
        if not snap:
            startup_authority_diagnostics["startup_authority_skipped"] = True
            startup_authority_diagnostics["skip_mark_reason"] = "no_confirmed_snapshot"
            return
        blockers = list(snap.get("reconciliation_blockers") or [])
        if PA_PERSIST_FAILURE_REASON in blockers:
            startup_authority_diagnostics["startup_authority_skipped"] = True
            startup_authority_diagnostics["skip_mark_reason"] = "pa_persist_failure_blocker"
            return
        if not st.has_startup_authority(tick_trade_generation):
            st.mark_startup_authority_established(tick_trade_generation)
            _record_process_startup_authority_owner(
                symbol=sym,
                live_setup_id=live_setup_id,
                trade_generation=tick_trade_generation,
            )
            startup_authority_diagnostics["startup_authority_marked"] = True
        elif startup_authority_diagnostics.get("skip_mark_reason") is None:
            startup_authority_diagnostics["skip_mark_reason"] = "already_established"

    if pa_economics_latched and not worker_pa_economic_writes_blocked:
        snap = confirmed_snapshot(sess_doc)
        blockers = list((snap or {}).get("reconciliation_blockers") or [])
        if post_fill_reconcile.get("confirmed") and snap and PA_PERSIST_FAILURE_REASON not in blockers:
            from hlm.reconciliation.worker_dependent_evidence import pa_economics_recovery_session_patch

            recovery_patch = pa_economics_recovery_session_patch(sess_doc)
            expected_gen = sess_doc.get("trade_generation")
            _record_session_persist_attempt()
            try:
                persist_real_session_patch(
                    sym,
                    live_setup_id,
                    recovery_patch,
                    expected_trade_generation=expected_gen,
                )
                pa_economics_recovered_durable = True
                session_durable_persist_ok = True
                _record_session_persist_ok()
                pa_economics_latched = False
                clear_worker_setup_pa_persist_latch(st)
                from .hlm_worker_execution_fault_v1 import clear_worker_execution_fault

                clear_worker_execution_fault(live_setup_id=live_setup_id)
            except HlmSessionRevisionStaleError:
                _record_session_persist_stale()
                pass
            except Exception as exc:
                from hlm.persistence.session_revision import RealSessionPersistError

                if isinstance(exc, RealSessionPersistError):
                    _record_session_persist_failed(exc)
                    pass
                else:
                    raise
    elif applied_exec_ids or lifecycle_outcomes or post_fill_reconcile.get("confirmed"):
        if not worker_pa_economic_writes_blocked:
            _record_session_persist_attempt()
            try:
                from .hlm_live_real_store_v1 import SESSION_PATCH_UNSET

                extra: dict[str, Any] = {}
                if manual_overrides_cleared_on_fill:
                    extra["manual_exit_overrides"] = SESSION_PATCH_UNSET
                    extra["manual_exit_override_meta"] = SESSION_PATCH_UNSET
                if lifecycle_outcomes:
                    _persist_pending_lifecycle_outcomes(
                        sym,
                        live_setup_id,
                        outcomes=lifecycle_outcomes,
                        confirmations_before=confirmations_before,
                        session_after=sess_doc,
                        worker_state=st,
                    )
                _persist_owned_session_field_delta(
                    sym,
                    live_setup_id,
                    before=tick_worker_owned_baseline,
                    after=sess_doc,
                    keys=tuple(k for k in _WS_INGEST_SESSION_OWNED_KEYS
                               if not lifecycle_outcomes or k not in _LIFECYCLE_PERSIST_KEYS),
                    extra_patch=extra or None,
                )
                session_durable_persist_ok = True
                _record_session_persist_ok()
            except HlmSessionRevisionStaleError:
                _record_session_persist_stale()
                pass
            except Exception as exc:
                from hlm.persistence.session_revision import RealSessionPersistError

                if isinstance(exc, RealSessionPersistError):
                    _record_session_persist_failed(exc)
                    pass
                elif not isinstance(exc, HlmSessionRevisionStaleError):
                    raise

    _maybe_mark_startup_authority_after_durable_persist()

    if session_durable_persist_ok and post_fill_reconcile.get("confirmed"):
        _try_publish_dashboard_state_after_persist(
            sym,
            live_setup_id,
            reason="post_fill_snapshot_confirmed",
            session_doc=sess_doc,
        )

    economics_blocked = worker_position_economics_blocked(
        sess_doc,
        pa_persist_failed_this_tick=worker_pa_economic_writes_blocked,
        pa_economics_latched=pa_economics_latched and not pa_economics_recovered_durable,
        unresolved_pa_persist_fault=unresolved_pa_persist_fault and not pa_economics_recovered_durable,
    )
    if not st.has_startup_authority(tick_trade_generation) and not entry_confirmed_priority_hedge:
        economics_blocked = True
    startup_authority_diagnostics["authority_after_tick"] = st.has_startup_authority(tick_trade_generation)
    startup_authority_diagnostics["startup_authority_pending_after_tick"] = not startup_authority_diagnostics[
        "authority_after_tick"
    ]
    startup_authority_diagnostics["economics_blocked"] = economics_blocked
    accounting = accounting_for_order_functions(sess_doc, st.accounting)
    if accounting is None and confirmed_snapshot(sess_doc) is not None:
        accounting = accounting_for_order_functions(sess_doc, None)
    ws_rest_tick_confirmation = None
    try:
        from .hlm_v2_ws_rest_confirmation_bridge_v1 import apply_productive_ws_rest_tick

        ws_rest_tick_confirmation = apply_productive_ws_rest_tick(
            ws_messages=confirmation_ws_messages,
            symbol=sym,
            live_setup_id=live_setup_id,
            session_doc=sess_doc,
            executor=executor,
            accounting=accounting,
        )
    except Exception:
        ws_rest_tick_confirmation = None
    if ws_ingest_only:
        from .hlm_live_real_projection_v1 import build_canonical_real_projection
        from .hlm_live_store_v1 import load_preview, resolve_live_preview_dir

        preview_for_proj = load_preview(sym, live_setup_id, root=resolve_live_preview_dir())
        try:
            build_canonical_real_projection(sess_doc, symbol=sym, preview=preview_for_proj)
        except Exception:
            pass
        lifecycle_followup = bool(applied_exec_ids)
        if not lifecycle_followup:
            for row in results:
                if row.get("ownership") != "owned":
                    continue
                lc = dict((row.get("observation") or {}).get("lifecycle") or row.get("lifecycle") or {})
                if lc.get("is_filled") or lc.get("cum_exec_qty"):
                    lifecycle_followup = True
                    break
        ingest_out: dict[str, Any] = {
            "ok": True,
            "ws_ingest_only": True,
            "observe_only": bool(observe_only),
            "worker_results": results,
            "post_fill_reconcile": post_fill_reconcile,
            "accounting": accounting.to_dict() if accounting else None,
            "actual_exchange_writes": 0,
            "lifecycle_followup": lifecycle_followup,
            "lifecycle_followup_reason": "applied_executions" if applied_exec_ids else "owned_order_lifecycle",
            "session_persist_diagnostics": session_persist_diagnostics,
            "startup_authority_diagnostics": startup_authority_diagnostics,
        }
        if ws_rest_tick_confirmation is not None:
            ingest_out["ws_rest_tick_confirmation"] = {
                "enabled": ws_rest_tick_confirmation.enabled,
                "used_confirmation_path": ws_rest_tick_confirmation.used_confirmation_path,
                "skip_reason": ws_rest_tick_confirmation.skip_reason,
                "pa_updated": ws_rest_tick_confirmation.pa_updated,
                "open_orders_source": (
                    ws_rest_tick_confirmation.open_orders_snapshot.source
                    if ws_rest_tick_confirmation.open_orders_snapshot
                    else None
                ),
            }
        if results:
            append_audit_event(
                symbol=sym,
                live_setup_id=live_setup_id,
                event_type="worker_ingest",
                payload={
                    "setup_id": base,
                    "results_count": len(results),
                    "ws_ingest_only": True,
                },
            )
        emit_ws_ingest_only_complete_trace(
            symbol=sym,
            live_setup_id=live_setup_id,
            worker_tick_id=tick_id,
            trade_generation=tick_trade_generation,
            results_count=len(results),
            applied_execution_ids=list(applied_exec_ids),
            lifecycle_followup=lifecycle_followup,
            session_persist_diagnostics=session_persist_diagnostics,
            startup_authority_diagnostics=startup_authority_diagnostics,
        )
        return ingest_out
    position_snapshot = engine._position_snapshot(st)  # type: ignore[attr-defined]
    be = (
        compute_combined_be(accounting, position_snapshot, calculated_at="real")
        if accounting and not economics_blocked
        else None
    )
    close_25 = False
    filled_partial_tp_order_ids = None
    close_rest_fill = False
    hedge_final_close = False
    if st.fills:
        from .hlm_setup_actions_v1 import HEDGE_CLOSE_REST, HEDGE_FINAL_CLOSE

        from .hlm_order_exchange_lifecycle_integration_v1 import (
            confirmed_partial_tp_fill_order_ids,
            hedge_close_25_full_fill_proven,
        )

        partial_rows = [
            row
            for row in (sess_doc.get("order_map") or {}).values()
            if isinstance(row, dict)
            and row.get("hedge_action") == "hedge_close_25"
        ]

        dual_identity = any(
            row.get("partial_tp_primary") is False
            for row in partial_rows
        )

        if dual_identity:
            filled_partial_tp_order_ids = confirmed_partial_tp_fill_order_ids(
                sess_doc,
                st.fills,
            )

            primary_ids = {
                str(row.get("order_id") or "")
                for row in partial_rows
                if row.get("partial_tp_primary") is True
                and row.get("order_id")
            }

            close_25 = bool(
                primary_ids.intersection(
                    filled_partial_tp_order_ids
                )
            )

        else:
            close_25 = hedge_close_25_full_fill_proven(
                sess_doc, st.fills
            )
        close_rest_fill = any(f.action == HEDGE_CLOSE_REST for f in st.fills)
        hedge_final_close = any(f.action == HEDGE_FINAL_CLOSE for f in st.fills)
    exit_sync = None
    writes = 0
    deferred = None
    open_rows = None
    open_rows_for_be = None
    fresh_positions_fn = None
    yield_state = {"rebuilt": False, "cooperative_yield": None}

    def _yield_tick(boundary: str) -> dict[str, Any] | None:
        """One safe-boundary check. Discards pre-yield snapshots when it yields."""
        nonlocal sess_doc, preview_doc, accounting, open_snapshot, open_rows, open_rows_for_be, fresh_positions_fn
        from .hlm_central_post_fill_reconcile_v1 import (
            accounting_for_order_functions,
            adopt_post_yield_position_read,
            fresh_positions_from_confirmed_snapshot,
        )
        from .hlm_hedge_worker_snapshot_v1 import fetch_worker_open_orders
        from .hlm_setup_cooperative_yield_v1 import CooperativeYieldAbort, note_periodic_yield_boundary

        def _persist_unknown_position() -> None:
            try:
                persist_real_session_patch(
                    sym,
                    live_setup_id,
                    {
                        "confirmed_position_snapshot": sess_doc.get("confirmed_position_snapshot"),
                        "opening_writes_blocked": True,
                    },
                )
            except HlmSessionRevisionStaleError:
                return

        try:
            refreshed = note_periodic_yield_boundary(
                boundary,
                refetch_positions=True,
                executor=executor,
            )
        except CooperativeYieldAbort as exc:
            adopt_post_yield_position_read(
                session_doc=sess_doc,
                reconcile=None,
                ledger=st.accounting,
                symbol=sym,
                live_setup_id=live_setup_id,
            )
            fresh_positions_fn = None
            _persist_unknown_position()
            return {
                "ok": False,
                "yield_recovery": exc.reason,
                "cooperative_yield": dict(exc.meta),
                "continuation": "safe_reconcile_recovery",
                "position_authority": "unknown",
                "actual_exchange_writes": writes,
            }
        if not refreshed:
            return None
        meta = dict(refreshed["meta"])
        if not refreshed.get("continue_reconcile"):
            return {
                "ok": True,
                "session_closed_during_yield": True,
                "continuation": refreshed.get("stop_reason"),
                "cooperative_yield": meta,
                "actual_exchange_writes": writes,
            }
        sess_doc = refreshed["session"]
        preview_doc = refreshed.get("preview")
        accounting = accounting_for_order_functions(sess_doc, st.accounting)
        open_snapshot = fetch_worker_open_orders(sym, executor)
        fetched = open_snapshot.as_list() if open_snapshot is not None and getattr(open_snapshot, "ok", False) else None
        open_rows = fetched
        open_rows_for_be = fetched
        meta["post_yield_rest_reads"] = int(meta.get("post_yield_rest_reads") or 0) + (1 if open_snapshot is not None else 0)
        meta["discarded_pre_yield_orders"] = True
        adopted = adopt_post_yield_position_read(
            session_doc=sess_doc,
            reconcile=meta.get("position_refresh") if isinstance(meta.get("position_refresh"), dict) else None,
            ledger=st.accounting,
            symbol=sym,
            live_setup_id=live_setup_id,
        )
        meta["post_yield_position"] = {
            "confirmed": bool(adopted.get("confirmed")),
            "unknown": bool(adopted.get("unknown")),
            "reason": adopted.get("reason"),
            "long_qty": adopted.get("long_qty"),
            "short_qty": adopted.get("short_qty"),
        }
        fresh_positions_fn = None
        if not adopted.get("confirmed"):
            _persist_unknown_position()
            return {
                "ok": False,
                "yield_recovery": "post_yield_position_unconfirmed",
                "cooperative_yield": meta,
                "continuation": "safe_reconcile_recovery",
                "position_authority": "unknown",
                "actual_exchange_writes": writes,
            }
        fresh = fresh_positions_from_confirmed_snapshot(sess_doc)
        if fresh:
            captured = dict(fresh)

            def _post_yield_positions(**kwargs: Any) -> dict[str, Any]:
                return dict(captured)

            fresh_positions_fn = _post_yield_positions
        accounting = accounting_for_order_functions(sess_doc, st.accounting)
        yield_state["rebuilt"] = True
        yield_state["cooperative_yield"] = meta
        return None
    from .hlm_live_gate_v1 import mock_execution_enabled

    if mock_execution_enabled():
        allow_dependent = True
    else:
        allow_dependent = entry_allows_dependent_orders(
            sess_doc.get("entry_submit_status"),
            adopt=bool(sess_doc.get("entry_adopted")),
            long_qty=accounting.long_qty if accounting else 0,
        )
    p1hfg_tick = None
    open_snapshot = None
    preview_doc = None
    if open_orders is not None:
        from .hlm_hedge_worker_snapshot_v1 import WorkerOpenOrdersSnapshot

        open_snapshot = WorkerOpenOrdersSnapshot(ok=True, orders=tuple(open_orders), source="caller")
    if accounting:
        from .hlm_hedge_execution_gate_v1 import hedge_execution_writes_allowed
        from .hlm_hedge_worker_snapshot_v1 import fetch_worker_open_orders, should_run_p1hfg_worker_tick
        from .hlm_live_real_session_v1 import HlmLiveRealSession
        from .hlm_live_store_v1 import load_preview, resolve_live_preview_dir
        from .hlm_manual_sim_lab_v1 import sim_hedge_close_25_confirmed_in_cycle

        if open_snapshot is None:
            confirmed_book = (
                ws_rest_tick_confirmation.open_orders_snapshot
                if ws_rest_tick_confirmation is not None
                and ws_rest_tick_confirmation.open_orders_snapshot is not None
                and ws_rest_tick_confirmation.open_orders_snapshot.ok
                else None
            )
            if confirmed_book is not None:
                open_snapshot = confirmed_book
            else:
                open_snapshot = fetch_worker_open_orders(sym, executor)
        open_rows = open_snapshot.as_list()
        preview_doc = load_preview(sym, live_setup_id, root=resolve_live_preview_dir())
        gate_on = hedge_execution_writes_allowed()
        run_p1hfg, run_reason = should_run_p1hfg_worker_tick(
            allow_dependent=allow_dependent,
            observe_only=bool(observe_only),
            hedge_gate_on=gate_on,
            session_doc=sess_doc,
            preview=preview_doc,
            open_orders=open_rows if open_snapshot.ok else None,
            open_orders_snapshot_ok=open_snapshot.ok,
            setup_id=base,
            long_qty_hint=(accounting.short_qty if is_short_primary else accounting.long_qty) if accounting else 0,
        )
        tick_body: dict[str, Any] = {
            "readiness_variant": "B" if (accounting.short_qty if is_short_primary else accounting.long_qty) > 0 else "A",
            "mock_close_25_confirmed": sim_hedge_close_25_confirmed_in_cycle(st.fills),
        }
        if entry_confirmed_priority_hedge:
            from .hlm_hedge_execution_timing_v1 import HedgeExecutionTiming

            tick_body["priority_hedge_dispatch"] = True
            tick_body["confirmed_short_qty" if is_short_primary else "confirmed_long_qty"] = format(confirmed_primary_qty, "f")
            tick_body["exchange_snapshot_reuse"] = {
                "variant": "B",
                "open_orders": open_rows if open_snapshot.ok else [],
            }
            _hedge_timing = HedgeExecutionTiming()
            tick_body["_hedge_exec_timing"] = _hedge_timing
        sess = HlmLiveRealSession.open(sym, live_setup_id, preview_root=resolve_live_preview_dir())
        if executor is not None:
            sess.executor = executor
        fresh_positions_fn = None
        _long_hint = (
            confirmed_long_qty
            if confirmed_long_qty is not None and confirmed_long_qty > 0
            else (
                worker_position_long_qty
                if worker_position_long_qty is not None and worker_position_long_qty > 0
                else None
            )
        )
        _short_hint = (
            confirmed_short_qty
            if confirmed_short_qty is not None and confirmed_short_qty > 0
            else worker_position_short_qty
        )
        confirmed_fresh = fresh_positions_from_confirmed_snapshot(sess_doc)
        if confirmed_fresh:
            _cf = confirmed_fresh

            def _fresh_from_confirmed(**kwargs: Any) -> dict[str, Any]:
                return dict(_cf)

            fresh_positions_fn = _fresh_from_confirmed
        elif (_long_hint is not None and _long_hint > 0) or (
            is_short_primary and _short_hint is not None and _short_hint > 0
        ):
            _src = "promoted_long_qty_probe" if confirmed_long_qty and confirmed_long_qty > 0 else "worker_position_probe"

            def _fresh_positions_from_hint(**kwargs: Any) -> dict[str, str]:
                hint_out: dict[str, str] = {"source": _src}
                if _long_hint is not None:
                    hint_out["long_qty"] = format(_long_hint, "f")
                if _short_hint is not None:
                    hint_out["short_qty"] = format(_short_hint, "f")
                return hint_out

            fresh_positions_fn = _fresh_positions_from_hint
        if close_25:
            sess_doc["hedge_close_25_fill_confirmed"] = True
            if sess_doc.get("trade_generation") is not None:
                sess_doc["hedge_close_25_fill_confirmed_generation"] = sess_doc.get("trade_generation")
            try:
                from .hlm_order_exchange_lifecycle_integration_v1 import mark_hedge_close_25_execution_accounting_complete

                mark_hedge_close_25_execution_accounting_complete(sess_doc)
            except Exception:
                pass
        _stop = _yield_tick("before_p1hfg")
        if _stop:
            return _stop
        if yield_state["rebuilt"]:
            sess._order_map = dict(sess_doc.get("order_map") or {})
            if preview_doc is not None:
                sess.preview = preview_doc
            run_p1hfg, run_reason = should_run_p1hfg_worker_tick(
                allow_dependent=allow_dependent,
                observe_only=bool(observe_only),
                hedge_gate_on=gate_on,
                session_doc=sess_doc,
                preview=preview_doc,
                open_orders=open_rows if open_snapshot.ok else None,
                open_orders_snapshot_ok=open_snapshot.ok,
                setup_id=base,
                long_qty_hint=(accounting.short_qty if is_short_primary else accounting.long_qty) if accounting else 0,
            )
        if run_p1hfg and gate_on and not economics_blocked:
            from .hlm_hedge_execution_v1 import process_p1hfg_tick

            chart_session = None
            try:
                from research_charts.workspace_session import get_workspace

                chart_session = get_workspace()
            except Exception:
                chart_session = None
            from .hlm_setup_cooperative_yield_v1 import protected_exchange_section

            _p1_guard = protected_exchange_section("p1hfg_tick")
            _p1_guard.__enter__()
            _sess_before_p1hfg = _snapshot_worker_owned_session_fields(sess_doc)
            try:
                p1hfg_tick = process_p1hfg_tick(
                    priority_entry_hedge_dispatch=entry_confirmed_priority_hedge,
                    symbol=sym,
                    live_setup_id=live_setup_id,
                    setup_id=base,
                    preview=preview_doc,
                    session_doc=sess_doc,
                    accounting=accounting,
                    executor=executor,
                    chart_session=chart_session,
                    open_orders=open_rows if open_snapshot.ok else None,
                    open_orders_snapshot_ok=open_snapshot.ok,
                    fresh_positions_fn=fresh_positions_fn,
                    submit_hedge_fn=lambda live_line_ref: sess.submit_line_order(
                        live_line_ref=live_line_ref,
                        body=tick_body,
                        _strategy_automatic_tick=True,
                    ),
                    submit_tp_fn=lambda prep: (
                        sess.executor.submit_trading_stop_prep(prep, symbol=sym, setup_id=base)
                        if sess.executor is not None
                        else {"ok": False, "error": "no_executor", "actual_exchange_writes": 0}
                    ),
                    partial_tp_fill_confirmed=bool(
                        close_25 or tick_body.get("mock_close_25_confirmed")
                    ),
                    filled_partial_tp_order_ids=filled_partial_tp_order_ids,
                    close_rest_fill_confirmed=bool(close_rest_fill),
                    hedge_final_close_fill_confirmed=bool(hedge_final_close),
                    submit_close_rest_fn=lambda prep: (
                        sess.executor.submit_prepared_order(prep, symbol=sym, setup_id=base)
                        if sess.executor is not None
                        else {"ok": False, "error": "no_executor", "actual_exchange_writes": 0}
                    ),
                    submit_rehedge_fn=lambda prep: (
                        sess.executor.submit_prepared_order(prep, symbol=sym, setup_id=base)
                        if sess.executor is not None
                        else {"ok": False, "error": "no_executor", "actual_exchange_writes": 0}
                    ),
                    submit_rehedge_qty_amend_fn=lambda body: (
                        sess.executor.submit_hedge_conditional_qty_amend(
                            symbol=sym,
                            order_id=str(body.get("order_id") or ""),
                            qty=str(body.get("qty") or ""),
                            order_link_id=body.get("order_link_id"),
                            open_orders=open_rows if open_snapshot.ok else None,
                        )
                        if sess.executor is not None
                        else {"ok": False, "error": "no_executor", "actual_exchange_writes": 0}
                    ),
                    cancel_close_rest_fn=lambda row: (
                        sess.executor.cancel_setup_order(
                            symbol=sym,
                            setup_id=base,
                            order_id=str(row.get("order_id") or ""),
                            order_link_id=row.get("order_link_id"),
                        )
                        if sess.executor is not None and row.get("order_id")
                        else {"ok": False, "error": "no_cancel_target", "actual_exchange_writes": 0}
                    ),
                    cancel_partial_tp_fn=lambda row: (
                        sess.executor.cancel_obsolete_partial_tp(
                            symbol=sym,
                            setup_id=base,
                            order_id=str(row.get("order_id") or "") or None,
                            order_link_id=row.get("order_link_id"),
                        )
                        if sess.executor is not None
                        else {"ok": False, "error": "no_executor", "actual_exchange_writes": 0}
                    ),
                )
            except Exception as exc:
                from .hlm_worker_execution_fault_v1 import record_worker_execution_fault

                record_worker_execution_fault(
                    symbol=sym,
                    live_setup_id=live_setup_id,
                    stage="process_p1hfg_tick",
                    error_type=type(exc).__name__,
                    message=str(exc),
                )
                append_audit_event(
                    symbol=sym,
                    live_setup_id=live_setup_id,
                    event_type="execution_fault",
                    payload={
                        "stage": "process_p1hfg_tick",
                        "error_type": type(exc).__name__,
                        "message": str(exc)[:500],
                    },
                )
                p1hfg_tick = {
                    "ok": False,
                    "skipped": False,
                    "execution_fault": type(exc).__name__,
                    "message": str(exc)[:200],
                    "actual_exchange_writes": 0,
                }
            finally:
                _p1_guard.__exit__(None, None, None)
            p1hfg_tick["worker_run_reason"] = run_reason
            p1hfg_tick["open_orders_passed"] = len(open_rows)
            p1hfg_tick["open_orders_snapshot_ok"] = open_snapshot.ok
            writes += int(p1hfg_tick.get("actual_exchange_writes") or 0)
            _reason = str(p1hfg_tick.get("reason") or "")
            if p1hfg_tick.get("hedge_cancel") is not None or _reason.startswith("hedge_cancel_blocked") or _reason in (
                "no_confirmed_long",
                "positions_snapshot_invalid",
            ):
                assess = p1hfg_tick.get("long_position_assessment") or {}
                hc = p1hfg_tick.get("hedge_cancel") or {}
                append_audit_event(
                    symbol=sym,
                    live_setup_id=live_setup_id,
                    event_type="hedge_cancel_position_decision",
                    payload={
                        "worker_run_reason": run_reason,
                        "position_confirmation_status": p1hfg_tick.get("long_position_state"),
                        "position_source": assess.get("sources"),
                        "rest_norm_reason": assess.get("rest_norm_reason"),
                        "allow_hedge_open_cancel": assess.get("allow_hedge_open_cancel"),
                        "hedge_cancel_blocked": bool(hc.get("blocked")),
                        "hedge_cancel_skipped_writes": bool(hc.get("skipped_writes")),
                        "cancel_block_reason": assess.get("cancel_block_reason"),
                        "reconciliation_result": assess.get("rest_norm_reason") or assess.get("state"),
                        "tick_reason": _reason or None,
                        "actual_exchange_writes": int(p1hfg_tick.get("actual_exchange_writes") or 0),
                        "hedge_cancel_pending_count": hc.get("pending_count"),
                    },
                )
            try:
                _persist_owned_session_field_delta(
                    sym, live_setup_id, before=_sess_before_p1hfg, after=sess_doc,
                    keys=_P1HFG_WORKER_OWNED_SESSION_KEYS,
                )
            except HlmSessionRevisionStaleError as exc:
                p1hfg_tick["execution_fault"] = type(exc).__name__
                p1hfg_tick["message"] = str(exc)
                p1hfg_tick["session_persist_blocked"] = True
            if not p1hfg_tick.get("execution_fault"):
                _try_publish_dashboard_state_after_persist(
                    sym,
                    live_setup_id,
                    reason="worker_p1hfg_persist",
                    session_doc=load_real_session(sym, live_setup_id),
                )
            if preview_doc is not None and not p1hfg_tick.get("execution_fault"):
                try:
                    from .hlm_live_store_v1 import resolve_live_preview_dir, save_preview

                    save_preview(preview_doc, root=resolve_live_preview_dir())
                except Exception:
                    pass
            if not p1hfg_tick.get("execution_fault"):
                from .hlm_worker_execution_fault_v1 import clear_worker_execution_fault

                clear_worker_execution_fault(live_setup_id=live_setup_id)
            try:
                _p1_timing = (p1hfg_tick.get("timing") or {}) if isinstance(p1hfg_tick, dict) else {}
                _p1_meta = _p1_timing.get("meta") if isinstance(_p1_timing.get("meta"), dict) else {}
                _hedge_line_submit = _p1_meta.get("hedge_line_submit")
                if isinstance(_hedge_line_submit, dict) and (_hedge_line_submit.get("intervals_ms") or {}):
                    _hedge_ev0 = None
                    for _hev in p1hfg_tick.get("hedge_events") or []:
                        if isinstance(_hev, dict):
                            _hedge_ev0 = _hev
                            break
                    _hedge_oid = None
                    _live_line_ref = None
                    if _hedge_ev0:
                        _live_line_ref = _hedge_ev0.get("live_line_ref")
                        _conf = _hedge_ev0.get("confirm") if isinstance(_hedge_ev0.get("confirm"), dict) else {}
                        _hedge_oid = _conf.get("order_id") or _hedge_ev0.get("order_id")
                    from .hlm_execution_trace_obs_v1 import emit_hedge_line_submit_timing

                    emit_hedge_line_submit_timing(
                        symbol=sym,
                        live_setup_id=live_setup_id,
                        trade_generation=sess_doc.get("trade_generation"),
                        hedge_line_submit=_hedge_line_submit,
                        worker_run_reason=str(p1hfg_tick.get("worker_run_reason") or run_reason or ""),
                        priority_hedge_dispatch=bool(
                            entry_confirmed_priority_hedge or tick_body.get("priority_hedge_dispatch")
                        ),
                        actual_exchange_writes=int(p1hfg_tick.get("actual_exchange_writes") or 0),
                        hedge_order_id=str(_hedge_oid) if _hedge_oid else None,
                        live_line_ref=str(_live_line_ref) if _live_line_ref else None,
                    )
            except Exception:
                pass
        from .hlm_hedge_execution_scope_v1 import hedge_worker_legacy_dependent_writes_allowed

        legacy_writes = hedge_worker_legacy_dependent_writes_allowed() and not hedge_dispatch_only
        _stop = _yield_tick("before_deferred_activation")
        if _stop:
            return _stop
        if not observe_only and allow_dependent and legacy_writes and not economics_blocked:
            from .hlm_setup_cooperative_yield_v1 import protected_exchange_section

            with protected_exchange_section("deferred_activation"):
                deferred = sess.activate_deferred_orders(body=tick_body)
            writes += int(deferred.get("actual_exchange_writes") or 0)
    open_rows_for_be = open_snapshot.as_list() if open_snapshot is not None and open_snapshot.ok else None
    _stop = _yield_tick("before_initial_tp")
    if _stop:
        return _stop
    from .hlm_live_real_exit_lifecycle_v1 import direction_profile_for_real

    _init_tp_profile = direction_profile_for_real(sess_doc, preview_doc)
    _init_tp_primary_qty = (
        accounting.short_qty if _init_tp_profile.is_short_primary() else accounting.long_qty
    ) if accounting else Decimal("0")
    _init_tp_hedge_qty = (
        accounting.long_qty if _init_tp_profile.is_short_primary() else accounting.short_qty
    ) if accounting else Decimal("0")
    if (
        accounting
        and not observe_only
        and not hedge_dispatch_only
        and not sess_doc.get("dynamic_exits_armed")
        and _init_tp_primary_qty > 0
        and _init_tp_hedge_qty <= 0
    ):
        from .hlm_live_real_initial_tp_authorization_v1 import initial_long_tp_worker_writes_authorized
        from .hlm_live_real_exit_lifecycle_v1 import plan_real_initial_long_tp_sync

        init_auth = initial_long_tp_worker_writes_authorized(
            session_doc=sess_doc,
            symbol=sym,
            live_setup_id=live_setup_id,
            accounting=accounting,
            open_orders=open_rows_for_be,
            open_orders_snapshot_ok=bool(open_snapshot.ok) if open_snapshot is not None else True,
            preview=preview_doc,
            setup_id=base,
        )
        try:
            from .hlm_execution_trace_v1 import trace_emit

            trace_emit(
                stage="worker",
                event_type="initial_long_tp_decision",
                payload={
                    "eligible": bool(init_auth.get("authorized")),
                    "reason": init_auth.get("reason"),
                    "submitted": False,
                    "trade_generation": sess_doc.get("trade_generation"),
                    "initial_long_tp_price": init_auth.get("initial_long_tp_price"),
                },
                symbol=sym,
                live_setup_id=live_setup_id,
            )
        except Exception:
            pass
        try:
            from .hlm_productive_component_obs_v1 import obs_initial_long_tp_sync

            obs_initial_long_tp_sync(
                symbol=sym,
                live_setup_id=live_setup_id,
                trade_generation=sess_doc.get("trade_generation"),
                authorized=bool(init_auth.get("authorized")),
                reason=init_auth.get("reason"),
                submitted=False,
                actual_exchange_writes=0,
                initial_long_tp_price=init_auth.get("initial_long_tp_price"),
            )
        except Exception:
            pass
        if (
            init_auth.get("authorized")
            and not dependent_position_writes_blocked(sess_doc)
            and not economics_blocked
        ):
            legs_init = _exit_legs_from_session(sym, live_setup_id)
            prep_init = plan_real_initial_long_tp_sync(
                symbol=sym,
                setup_id=base,
                session_doc=sess_doc,
                preview=preview_doc,
                ledger=st.accounting,
                position_snapshot=engine._position_snapshot(st),  # type: ignore[attr-defined]
                existing_legs=legs_init,
            )
            if prep_init.get("ok") and not prep_init.get("skip_automatic_sync"):
                init_sync = sync_dynamic_exits_to_real_exchange(
                    symbol=sym,
                    setup_id=base,
                    accounting=prep_init["accounting"],
                    position_snapshot=engine._position_snapshot(st),  # type: ignore[attr-defined]
                    existing_legs=legs_init,
                    live_setup_id=live_setup_id,
                    executor=executor,
                    exit_levels=prep_init.get("exit_levels"),
                    sync_plan=prep_init.get("sync_plan"),
                    composite_exit_revision=prep_init.get("composite_exit_revision"),
                    session_doc=sess_doc,
                    open_orders=open_rows_for_be,
                    open_orders_snapshot_ok=bool(open_snapshot.ok) if open_snapshot is not None else True,
                    preview=preview_doc,
                )
                writes += int((init_sync or {}).get("actual_exchange_writes") or 0)
                try:
                    from .hlm_execution_trace_v1 import trace_emit

                    trace_emit(
                        stage="worker",
                        event_type="initial_long_tp_decision",
                        payload={
                            "eligible": True,
                            "submitted": int((init_sync or {}).get("actual_exchange_writes") or 0) > 0,
                            "skipped": bool((init_sync or {}).get("skipped")),
                            "actual_exchange_writes": int((init_sync or {}).get("actual_exchange_writes") or 0),
                            "trade_generation": sess_doc.get("trade_generation"),
                        },
                        symbol=sym,
                        live_setup_id=live_setup_id,
                    )
                except Exception:
                    pass
                try:
                    from .hlm_productive_component_obs_v1 import obs_initial_long_tp_sync

                    obs_initial_long_tp_sync(
                        symbol=sym,
                        live_setup_id=live_setup_id,
                        trade_generation=sess_doc.get("trade_generation"),
                        authorized=True,
                        reason=None,
                        submitted=int((init_sync or {}).get("actual_exchange_writes") or 0) > 0,
                        actual_exchange_writes=int((init_sync or {}).get("actual_exchange_writes") or 0),
                        skipped=bool((init_sync or {}).get("skipped")),
                        skip_reason=(init_sync or {}).get("skip_reason") if isinstance(init_sync, dict) else None,
                        initial_long_tp_price=init_auth.get("initial_long_tp_price"),
                    )
                except Exception:
                    pass
                if init_sync and not init_sync.get("skipped"):
                    from .hlm_live_real_exit_leg_v1 import merge_worker_exit_legs

                    legs_init = merge_worker_exit_legs(
                        legs_init,
                        init_sync,
                        symbol=sym,
                        session_doc=sess_doc,
                        accounting=accounting,
                        exit_levels=prep_init.get("exit_levels"),
                        composite_exit_revision=prep_init.get("composite_exit_revision"),
                        executor=executor,
                    )
                    sess_doc["exit_legs"] = legs_init
                    _persist_exit_legs_and_applied_revision(
                        sym, live_setup_id, session_doc=sess_doc, legs=legs_init
                    )
                    if preview_doc is not None:
                        try:
                            from .hlm_live_preview_sync_v1 import (
                                persist_confirmed_initial_long_tp_to_preview_and_chart,
                            )
                            from research_charts.workspace_session import get_workspace

                            ws_tp = get_workspace()
                            persist_confirmed_initial_long_tp_to_preview_and_chart(
                                session_doc=sess_doc,
                                preview=preview_doc,
                                workspace=ws_tp,
                            )
                        except Exception:
                            pass
            elif prep_init.get("skip_automatic_sync"):
                sync_dynamic_exits_to_real_exchange(
                    symbol=sym,
                    setup_id=base,
                    accounting=prep_init["accounting"],
                    position_snapshot=engine._position_snapshot(st),  # type: ignore[attr-defined]
                    existing_legs=legs_init,
                    live_setup_id=live_setup_id,
                    executor=executor,
                    exit_levels=prep_init.get("exit_levels"),
                    sync_plan=prep_init.get("sync_plan"),
                    skip_automatic_sync=True,
                    skip_reason=prep_init.get("skip_reason"),
                    composite_exit_revision=prep_init.get("composite_exit_revision"),
                    session_doc=sess_doc,
                    open_orders=open_rows_for_be,
                    open_orders_snapshot_ok=bool(open_snapshot.ok) if open_snapshot is not None else True,
                    preview=preview_doc,
                )
    _stop = _yield_tick("before_dynamic_be")
    if _stop:
        return _stop
    if accounting and not observe_only and not hedge_dispatch_only:
        from .hlm_live_real_dynamic_be_authorization_v1 import dynamic_be_exit_worker_writes_authorized

        be_auth = dynamic_be_exit_worker_writes_authorized(
            session_doc=sess_doc,
            symbol=sym,
            live_setup_id=live_setup_id,
            accounting=accounting,
            open_orders=open_rows_for_be,
            open_orders_snapshot_ok=bool(open_snapshot.ok) if open_snapshot is not None else True,
            preview=preview_doc,
        )
        exit_sync_for_obs: dict[str, Any] | None = None
        be_legs_before_obs = None
        be_legs_after_obs = None
        if (
            be_auth.get("authorized")
            and not dependent_position_writes_blocked(sess_doc)
            and not economics_blocked
        ):
            from .hlm_live_real_exit_lifecycle_v1 import plan_real_dynamic_exit_sync

            legs = _exit_legs_from_session(sym, live_setup_id)
            be_legs_before_obs = {
                key: {field: row.get(field) for field in (
                    "requested_normalized_price",
                    "exchange_confirmed_price",
                    "confirmed_price",
                    "confirmation_status",
                    "applied_exit_revision",
                )}
                for key, row in legs.items()
                if key in ("long_tp", "short_sl", "short_tp", "long_sl")
                and isinstance(row, dict)
            }
            prep = plan_real_dynamic_exit_sync(
                symbol=sym,
                setup_id=base,
                session_doc=sess_doc,
                preview=preview_doc,
                ledger=st.accounting,
                position_snapshot=engine._position_snapshot(st),  # type: ignore[attr-defined]
                existing_legs=legs,
            )
            if prep.get("blocked"):
                exit_sync = {
                    "ok": False,
                    "blocked": True,
                    "reason": prep.get("reason"),
                    "authorization_blockers": ["position_reconciliation_pending"]
                    if prep.get("reason") == "position_reconciliation_pending"
                    else None,
                }
            elif prep.get("skipped"):
                exit_sync = prep
            elif prep.get("skip_automatic_sync"):
                exit_sync = sync_dynamic_exits_to_real_exchange(
                    symbol=sym,
                    setup_id=base,
                    accounting=prep["accounting"],
                    position_snapshot=engine._position_snapshot(st),  # type: ignore[attr-defined]
                    existing_legs=legs,
                    live_setup_id=live_setup_id,
                    executor=executor,
                    exit_levels=prep.get("exit_levels"),
                    sync_plan=prep.get("sync_plan"),
                    skip_automatic_sync=True,
                    skip_reason=prep.get("skip_reason"),
                    composite_exit_revision=prep.get("composite_exit_revision"),
                    session_doc=sess_doc,
                    open_orders=open_rows_for_be,
                    open_orders_snapshot_ok=bool(open_snapshot.ok) if open_snapshot is not None else True,
                    preview=preview_doc,
                )
            elif prep.get("ok"):
                from .hlm_setup_cooperative_yield_v1 import protected_exchange_section

                _be_guard = protected_exchange_section("dynamic_be_legs")
                _be_guard.__enter__()
                try:
                    exit_sync = sync_dynamic_exits_to_real_exchange(
                        symbol=sym,
                        setup_id=base,
                        accounting=prep["accounting"],
                        position_snapshot=engine._position_snapshot(st),  # type: ignore[attr-defined]
                        existing_legs=legs,
                        live_setup_id=live_setup_id,
                        executor=executor,
                        exit_levels=prep.get("exit_levels"),
                        sync_plan=prep.get("sync_plan"),
                        composite_exit_revision=prep.get("composite_exit_revision"),
                        session_doc=sess_doc,
                        open_orders=open_rows_for_be,
                        open_orders_snapshot_ok=bool(open_snapshot.ok) if open_snapshot is not None else True,
                        preview=preview_doc,
                    )
                except Exception as exc:
                    gate = (be_auth.get("gate") or {}) if isinstance(be_auth, dict) else {}
                    from .hlm_live_real_dynamic_be_authorization_v1 import (
                        recover_dynamic_be_exit_coordinator_intent_on_fault,
                    )

                    recover_dynamic_be_exit_coordinator_intent_on_fault(
                        session_doc=sess_doc,
                        symbol=sym,
                        live_setup_id=live_setup_id,
                        action_id=str(gate.get("action_id") or "") or None,
                        error_type=type(exc).__name__,
                        message=str(exc),
                    )
                    raise
                finally:
                    _be_guard.__exit__(None, None, None)
            else:
                exit_sync = {"ok": False, "reason": (prep.get("sync_plan") or {}).get("reason")}
            exit_sync_for_obs = exit_sync if isinstance(exit_sync, dict) else None
            writes += int((exit_sync or {}).get("actual_exchange_writes") or 0)
            if exit_sync and not exit_sync.get("skipped"):
                from .hlm_live_real_exit_leg_v1 import merge_worker_exit_legs

                legs = merge_worker_exit_legs(
                    legs,
                    exit_sync,
                    symbol=sym,
                    session_doc=sess_doc,
                    accounting=accounting,
                    exit_levels=prep.get("exit_levels") if isinstance(prep, dict) else None,
                    composite_exit_revision=prep.get("composite_exit_revision") if isinstance(prep, dict) else None,
                    executor=executor,
                )
                _persist_exit_legs_and_applied_revision(
                    sym, live_setup_id, session_doc=sess_doc, legs=legs
                )
                from .hlm_live_real_dynamic_be_authorization_v1 import (
                    try_finalize_dynamic_be_exit_pending_intent_on_legs_confirmed,
                )

                try_finalize_dynamic_be_exit_pending_intent_on_legs_confirmed(
                    session_doc=sess_doc,
                    symbol=sym,
                    live_setup_id=live_setup_id,
                )
            elif sess_doc.get("applied_exit_revision"):
                _persist_exit_legs_and_applied_revision(
                    sym, live_setup_id, session_doc=sess_doc
                )
        elif not be_auth.get("authorized") and accounting is not None and Decimal(str(accounting.long_qty or 0)) > 0:
            exit_sync_for_obs = {
                "ok": False,
                "blocked": True,
                "reason": be_auth.get("reason"),
                "authorization_blockers": [be_auth.get("reason")],
            }
        try:
            from .hlm_productive_component_obs_v1 import obs_dynamic_be_exit_sync

            if be_legs_before_obs is not None and not (
                (exit_sync_for_obs or {}).get("skipped")
            ):
                be_legs_after_obs = {
                    key: {field: row.get(field) for field in (
                        "requested_normalized_price",
                        "exchange_confirmed_price",
                        "confirmed_price",
                        "confirmation_status",
                        "applied_exit_revision",
                    )}
                    for key, row in legs.items()
                    if key in ("long_tp", "short_sl", "short_tp", "long_sl")
                    and isinstance(row, dict)
                }
            obs_dynamic_be_exit_sync(
                symbol=sym,
                live_setup_id=live_setup_id,
                trade_generation=sess_doc.get("trade_generation"),
                authorized=bool(be_auth.get("authorized")),
                reason=be_auth.get("reason"),
                actual_exchange_writes=int((exit_sync_for_obs or {}).get("actual_exchange_writes") or 0),
                blocked=bool((exit_sync_for_obs or {}).get("blocked")),
                skipped=bool((exit_sync_for_obs or {}).get("skipped")) if exit_sync_for_obs else None,
                skip_reason=(exit_sync_for_obs or {}).get("skip_reason") or (exit_sync_for_obs or {}).get("reason"),
                combined_be=be.to_dict() if be else None,
                exit_legs_before=be_legs_before_obs
                    if be_legs_after_obs is not None else None,
                exit_legs_after=be_legs_after_obs,
            )
        except Exception:
            pass
    _stop = _yield_tick("before_full_trade_closure")
    if _stop:
        return _stop
    if accounting and not observe_only and not hedge_dispatch_only and st.accounting:
        from .hlm_live_full_trade_closure_v1 import process_full_trade_be_closure_tick

        closure_owned_before = _snapshot_session_owned_fields(sess_doc, _CLOSURE_SESSION_OWNED_KEYS)
        closure = process_full_trade_be_closure_tick(
            symbol=sym,
            live_setup_id=live_setup_id,
            setup_id=base,
            session_doc=sess_doc,
            ledger=st.accounting,
            executor=executor,
            preview=preview_doc,
            open_orders=open_rows_for_be,
            open_orders_snapshot_ok=bool(open_snapshot.ok) if open_snapshot is not None else True,
            applied_execution_ids=applied_exec_ids,
            applied_fill_orders=applied_fill_orders,
            ledger_fills=list(st.fills or []),
        )
        if closure and not closure.get("skipped"):
            writes += int(closure.get("actual_exchange_writes") or 0)
            try:
                _persist_owned_session_field_delta(
                    sym,
                    live_setup_id,
                    before=closure_owned_before,
                    after=sess_doc,
                    keys=_CLOSURE_SESSION_OWNED_KEYS,
                    unset_removed=True,
                )
            except HlmSessionRevisionStaleError:
                pass
            except Exception as exc:
                from hlm.persistence.session_revision import RealSessionPersistError

                if not isinstance(exc, RealSessionPersistError):
                    raise
            if closure.get("preview_trade_lifecycle_reset") and preview_doc is not None:
                try:
                    from .hlm_live_store_v1 import resolve_live_preview_dir, save_preview

                    save_preview(preview_doc, root=resolve_live_preview_dir())
                except Exception:
                    pass
    if results:
        append_audit_event(
            symbol=sym,
            live_setup_id=live_setup_id,
            event_type="worker_ingest",
            payload={
                "setup_id": base,
                "results_count": len(results),
                "combined_be": be.to_dict() if be else None,
                "hedge_close_25_confirmed": close_25,
            },
        )
    initial_tp_completion = None
    _stop = _yield_tick("before_initial_tp_completion")
    if _stop:
        return _stop
    if (
        accounting
        and allow_dependent
        and not observe_only
        and not hedge_dispatch_only
        and not economics_blocked
    ):
        from .hlm_exit_remainder_apply_v1 import reconcile_initial_long_tp_setup_completion
        from .hlm_live_real_initial_tp_authorization_v1 import initial_long_tp_setup_completion_authorized

        comp_auth = initial_long_tp_setup_completion_authorized(
            session_doc=sess_doc,
            symbol=sym,
            live_setup_id=live_setup_id,
            accounting=accounting,
            open_orders=open_rows_for_be,
            open_orders_snapshot_ok=bool(open_snapshot.ok) if open_snapshot is not None else True,
            preview=preview_doc,
            setup_id=base,
        )
        if comp_auth.get("authorized"):
            initial_tp_completion = reconcile_initial_long_tp_setup_completion(
                symbol=sym,
                setup_id=base,
                accounting=accounting,
                executor=executor,
                ws_confirmed_final=bool(results),
                session_doc=sess_doc,
            )
            writes += int(initial_tp_completion.get("actual_exchange_writes") or 0)
            if initial_tp_completion.get("setup_completed"):
                sess_doc["setup_completed"] = True
                sess_doc["deferred_disabled"] = True
                sess_doc["opening_writes_blocked"] = True
    def _worker_last_tick_for_session(row: dict[str, Any] | None) -> dict[str, Any] | None:
        if not isinstance(row, dict):
            return None
        sanitized = dict(row)
        sanitized.pop("observation_seq", None)
        pa = sanitized.get("position_authority")
        if isinstance(pa, dict):
            pa_public = dict(pa)
            pa_public.pop("observation_seq", None)
            sanitized["position_authority"] = pa_public
        return sanitized

    tail_patch: dict[str, Any] = {
        "worker_last_tick": _worker_last_tick_for_session(results[-1] if results else None),
    }
    if initial_tp_completion and initial_tp_completion.get("setup_completed"):
        tail_patch["setup_completed"] = True
        tail_patch["deferred_disabled"] = True
    try:
        persist_real_session_patch(sym, live_setup_id, tail_patch)
    except HlmSessionRevisionStaleError as exc:
        return {
            "ok": False,
            "execution_fault": type(exc).__name__,
            "message": str(exc),
            "session_persist_blocked": True,
            "actual_exchange_writes": writes,
            "worker_results": results,
        }
    except Exception as exc:
        from hlm.persistence.session_revision import RealSessionPersistError

        if isinstance(exc, RealSessionPersistError):
            return {
                "ok": False,
                "execution_fault": type(exc).__name__,
                "message": str(exc),
                "session_persist_blocked": True,
                "actual_exchange_writes": writes,
                "worker_results": results,
            }
        raise
    _try_publish_dashboard_state_after_persist(
        sym,
        live_setup_id,
        reason="worker_tail_persist",
        session_doc={**sess_doc, **tail_patch},
    )
    ws_position_authority = None
    for row in reversed(results):
        pa = row.get("position_authority")
        if pa:
            ws_position_authority = pa
            break
    chart_lifecycle_v2 = None
    if preview_doc is not None and results:
        from .hlm_live_store_v1 import resolve_live_preview_dir, save_preview
        from .hlm_v2_chart_line_dashboard_integration_v1 import maybe_chart_lifecycle_from_worker_results

        chart_lifecycle_v2 = maybe_chart_lifecycle_from_worker_results(
            preview=preview_doc,
            session_doc=sess_doc,
            worker_results=results,
            sym=sym,
        )
        if chart_lifecycle_v2:
            save_preview(preview_doc, root=resolve_live_preview_dir())
    tick_out: dict[str, Any] = {
        "ok": True,
        "observe_only": bool(observe_only),
        "worker_results": results,
        "position_authority": ws_position_authority,
        "accounting": accounting.to_dict() if accounting else None,
        "combined_be": be.to_dict() if be else None,
        "post_fill_reconcile": post_fill_reconcile,
        "confirmed_position_snapshot": sess_doc.get("confirmed_position_snapshot"),
        "position_reconciliation_blocked": economics_blocked,
        "worker_pa_economic_writes_blocked": worker_pa_economic_writes_blocked,
        "hedge_close_25_fill_confirmed": close_25,
        "dynamic_exit_sync": exit_sync,
        "deferred_submit": deferred,
        "p1hfg_hedge_tick": p1hfg_tick,
        "initial_tp_completion": initial_tp_completion,
        "actual_exchange_writes": writes,
        "session_persist_diagnostics": session_persist_diagnostics,
        "startup_authority_diagnostics": startup_authority_diagnostics,
    }
    if yield_state.get("cooperative_yield"):
        tick_out["cooperative_yield"] = dict(yield_state["cooperative_yield"])
    if chart_lifecycle_v2:
        tick_out["chart_lifecycle_v2"] = chart_lifecycle_v2
    try:
        from .hlm_worker_setup_readiness_v1 import publish_worker_setup_readiness_from_session

        publish_worker_setup_readiness_from_session(
            session_doc=sess_doc,
            live_setup_id=live_setup_id,
        )
    except Exception:
        pass
    emit_worker_tick_outcome_trace(
        symbol=sym,
        live_setup_id=live_setup_id,
        worker_tick_id=tick_id,
        trade_generation=tick_trade_generation,
        session_persist_diagnostics=session_persist_diagnostics,
        startup_authority_diagnostics=startup_authority_diagnostics,
    )
    return tick_out


def ingest_real_worker_messages(
    messages: list[dict[str, Any]],
    *,
    symbol: str,
    setup_id: str,
) -> list[dict[str, Any]]:
    """Test hook — push WS-shaped execution payloads without network."""
    engine = get_engine(symbol=symbol, setup_id=setup_id)
    out: list[dict[str, Any]] = []
    for msg in messages:
        out.extend(engine.ingest_ws_message(msg))
    return out