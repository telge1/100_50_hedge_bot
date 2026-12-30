"""HLM worker accounting engine — merge, dedupe, ledger, BE prepare."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from .hlm_combined_be_v1 import compute_combined_be
from .hlm_execution_merge_v1 import (
    ExecutionMergeBook,
    apply_merged_to_ledger,
    historical_plain_exec_identity_ambiguous,
)
from .hlm_exit_sync_v1 import plan_dynamic_be_exit_sync
from hlm.accounting import accounting_fill_identity_key

from .hlm_fast_execution_v1 import composite_execution_identity, topic_kind
from .hlm_position_model_v1 import (
    BIAS_NEUTRAL,
    DATA_SOURCE_EXCHANGE,
    SNAPSHOT_ACTIVE,
    SNAPSHOT_INACTIVE,
    HlmPositionSnapshot,
    parse_bybit_position_row,
    utc_now_iso,
)
from .hlm_recovery_v1 import PersistedExecDedupe
from .hlm_setup_ledger_v1 import HlmAccountingState, HlmSetupFill, replay_ledger
from .hlm_setup_registry_v1 import registry_snapshot
from .hlm_setup_actions_v1 import HEDGE_CLOSE_25, HEDGE_CLOSE_REST, HEDGE_OPEN_50, MAIN_LONG_OPEN, MAIN_SHORT_OPEN, RE_HEDGE_50
from .hlm_worker_guard_v1 import assert_worker_orders_disabled
from .hlm_worker_ownership_v1 import classify_event_ownership
from .hlm_worker_status_v1 import save_worker_status, utc_now


def _session_bound_hedge_order_ids(session_doc: dict[str, Any]) -> set[str]:
    ids: set[str] = set()
    omap = session_doc.get("order_map") or {}
    if isinstance(omap, dict):
        for key, row in omap.items():
            if not str(key).startswith("ll-"):
                continue
            if isinstance(row, dict):
                oid = str(row.get("order_id") or "").strip()
                if oid:
                    ids.add(oid)
    lc = session_doc.get("hedge_lifecycle_p1hfg") or {}
    if isinstance(lc, dict):
        for field in ("hedge_order_id", "rehedge_order_id", "close_rest_order_id"):
            oid = str(lc.get(field) or "").strip()
            if oid:
                ids.add(oid)
    return ids


@dataclass
class WorkerSetupState:
    setup_id: str
    symbol: str
    merge_book: ExecutionMergeBook = field(default_factory=ExecutionMergeBook)
    dedupe: PersistedExecDedupe | None = None
    fills: list[HlmSetupFill] = field(default_factory=list)
    accounting: HlmAccountingState | None = None
    position_long: dict[str, Any] = field(default_factory=dict)
    position_short: dict[str, Any] = field(default_factory=dict)
    quarantine: list[dict[str, Any]] = field(default_factory=list)
    recorded_trade_generation: int | None = None
    pa_persist_economics_latched_generation: int | str | None = None
    startup_authority_established_generation: int | str | None = None

    def has_startup_authority(self, trade_generation: Any) -> bool:
        if self.startup_authority_established_generation is None:
            return False
        if trade_generation is None:
            return True
        return str(self.startup_authority_established_generation) == str(trade_generation)

    def mark_startup_authority_established(self, trade_generation: Any) -> None:
        self.startup_authority_established_generation = trade_generation

    def dedupe_store(self) -> PersistedExecDedupe:
        if self.dedupe is None:
            self.dedupe = PersistedExecDedupe(self.setup_id)
        return self.dedupe


class HlmWorkerEngine:
    def __init__(self) -> None:
        assert_worker_orders_disabled()
        self._setups: dict[str, WorkerSetupState] = {}
        self._require_full = True

    def _ledger_path(self, setup_id: str) -> Path:
        from .hlm_worker_status_v1 import worker_data_dir

        safe = setup_id.replace("/", "_")
        return worker_data_dir() / f"ledger_{safe}.json"

    def ensure_setup(self, symbol: str, setup_id: str) -> WorkerSetupState:
        key = f"{symbol.upper()}:{setup_id}"
        if key not in self._setups:
            st = WorkerSetupState(setup_id=setup_id, symbol=symbol.upper())
            self._load_fills(st)
            self._setups[key] = st
        return self._setups[key]

    def _load_fills(self, st: WorkerSetupState) -> None:
        path = self._ledger_path(st.setup_id)
        if not path.is_file():
            st.accounting = replay_ledger([], hedge_setup_id=st.setup_id, symbol=st.symbol, data_source="WORKER")
            st.recorded_trade_generation = None
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            tg = raw.get("trade_generation")
            st.recorded_trade_generation = int(tg) if tg is not None else None
            fills_raw = raw.get("fills") or []
            fills: list[HlmSetupFill] = []
            for row in fills_raw:
                fills.append(
                    HlmSetupFill(
                        hedge_setup_id=st.setup_id,
                        symbol=st.symbol,
                        execution_id=str(row["execution_id"]),
                        order_id=row.get("order_id"),
                        order_link_id=row.get("order_link_id"),
                        timestamp=str(row.get("timestamp") or ""),
                        side=str(row.get("side") or ""),
                        position_idx=int(row.get("positionIdx") or row.get("position_idx") or 0),
                        action=str(row["action"]),
                        qty=Decimal(str(row["qty"])),
                        fill_price=Decimal(str(row["fill_price"])),
                        fee=Decimal(str(row["fee"])) if row.get("fee") is not None else None,
                        fee_currency=str(row.get("fee_currency") or "USDT"),
                        data_source=str(row.get("data_source") or "WORKER"),
                    )
                )
            st.fills = fills
            st.accounting = replay_ledger(fills, hedge_setup_id=st.setup_id, symbol=st.symbol, data_source="WORKER")
            dedupe = st.dedupe_store()
            hydrated = 0
            first_hydrated = ""
            for fill in fills:
                key = accounting_fill_identity_key(fill)
                eid = str(fill.execution_id or "").strip()
                ids_to_mark: list[str] = []
                if key:
                    ids_to_mark.append(key)
                if eid and eid != key:
                    ids_to_mark.append(eid)
                for mid in ids_to_mark:
                    if dedupe.mark(mid):
                        hydrated += 1
                        if not first_hydrated:
                            first_hydrated = mid
            try:
                from .hlm_execution_trace_obs_v1 import emit_dedupe_membership
                from .hlm_execution_trace_v1 import bind_trace_context

                live_sid = st.setup_id if str(st.setup_id).endswith("-live") else f"{st.setup_id}-live"
                bind_trace_context(symbol=st.symbol, live_setup_id=live_sid)
                emit_dedupe_membership(
                    exec_id=first_hydrated or (str(fills[0].execution_id) if fills else ""),
                    marker_present=True,
                    ledger_present=True,
                    resolver="load_fills_hydrate_from_ledger",
                    result="markers_aligned_with_ledger",
                    resolved=True,
                    extra={
                        "hydrated_markers": hydrated,
                        "ledger_fill_count": len(fills),
                        "accounting_applied": False,
                        "pre_hydrate_case_c": hydrated > 0,
                        "canonical_5b_correction": True,
                    },
                )
            except Exception:
                pass
        except (OSError, json.JSONDecodeError, KeyError, ValueError):
            st.accounting = replay_ledger([], hedge_setup_id=st.setup_id, symbol=st.symbol, data_source="WORKER")
            st.recorded_trade_generation = None

    def _persist_fills(self, st: WorkerSetupState) -> None:
        path = self._ledger_path(st.setup_id)
        payload = {
            "setup_id": st.setup_id,
            "symbol": st.symbol,
            "trade_generation": st.recorded_trade_generation,
            "fills": [f.to_dict() for f in st.fills],
        }
        try:
            path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            if st.dedupe:
                st.dedupe.save()
        except Exception as exc:
            try:
                from .hlm_execution_trace_obs_v1 import REASON_PERSIST_FAILED, emit_debug_event, emit_processing_outcome

                emit_debug_event(
                    "ledger_persist_result",
                    payload={"ok": False, "path": str(path), "error": str(exc)[:200], "fill_count": len(st.fills)},
                    symbol=st.symbol,
                    live_setup_id=st.setup_id if str(st.setup_id).endswith("-live") else f"{st.setup_id}-live",
                )
                emit_processing_outcome(reason=REASON_PERSIST_FAILED, payload={"path": str(path)}, symbol=st.symbol)
            except Exception:
                pass
            raise
        try:
            from .hlm_execution_trace_obs_v1 import REASON_APPLIED_PERSISTED, emit_debug_event, emit_processing_outcome

            emit_debug_event(
                "ledger_persist_result",
                payload={"ok": True, "path": str(path), "fill_count": len(st.fills)},
                symbol=st.symbol,
                live_setup_id=st.setup_id if str(st.setup_id).endswith("-live") else f"{st.setup_id}-live",
            )
            emit_processing_outcome(
                reason=REASON_APPLIED_PERSISTED,
                payload={"fill_count": len(st.fills)},
                symbol=st.symbol,
            )
        except Exception:
            pass

    def retire_setup_trade_state(
        self,
        st: WorkerSetupState,
        *,
        trade_generation: int | None,
        reason: str,
    ) -> dict[str, Any]:
        """Drop in-memory + on-disk fills/ledger for a completed trade (exchange already flat)."""
        before = {
            "long_qty": format(st.accounting.long_qty, "f") if st.accounting else "0",
            "short_qty": format(st.accounting.short_qty, "f") if st.accounting else "0",
            "fill_count": len(st.fills),
            "recorded_trade_generation": st.recorded_trade_generation,
        }
        st.fills = []
        st.merge_book = ExecutionMergeBook()
        st.quarantine = []
        st.position_long = {}
        st.position_short = {}
        st.accounting = replay_ledger([], hedge_setup_id=st.setup_id, symbol=st.symbol, data_source="WORKER")
        st.recorded_trade_generation = int(trade_generation) if trade_generation is not None else None
        st.startup_authority_established_generation = None
        if st.dedupe is not None:
            st.dedupe._seen = set()
            st.dedupe.save()
        self._persist_fills(st)
        self._publish_accounting(st)
        out = {
            "ok": True,
            "reason": reason,
            "trade_generation": st.recorded_trade_generation,
            "before": before,
        }
        try:
            from .hlm_execution_trace_v1 import trace_accounting_flow

            trace_accounting_flow(
                event_type="worker_trade_accounting_retired",
                symbol=st.symbol,
                payload={"setup_id": st.setup_id, **out},
            )
        except Exception:
            pass
        return out

    def active_setups(self) -> dict[str, str]:
        reg = registry_snapshot().get("symbol_setups") or {}
        return {str(k).upper(): str(v) for k, v in reg.items()}

    def ingest_ws_message(self, message: dict[str, Any]) -> list[dict[str, Any]]:
        try:
            import time as _time_obs

            from .hlm_execution_trace_obs_v1 import (
                attach_receiver_envelope,
                bind_context_from_message,
                emit_debug_event,
                emit_raw_private_message_once,
                get_obs,
            )

            if not get_obs(message).get("message_correlation_id"):
                message = attach_receiver_envelope(message if isinstance(message, dict) else {})
            bind_context_from_message(message)
            emit_raw_private_message_once(message)
            obs = get_obs(message)
            wait_ms = None
            recv = obs.get("received_mono")
            if isinstance(recv, (int, float)):
                wait_ms = round((_time_obs.monotonic() - float(recv)) * 1000.0, 2)
            emit_debug_event(
                "ws_message_dequeued",
                payload={"queue_wait_ms": wait_ms, "topic": message.get("topic")},
                message=message,
            )
        except Exception:
            pass
        topic = str(message.get("topic") or "")
        results: list[dict[str, Any]] = []
        if topic_kind(topic) in ("fast", "full"):
            setups = self.active_setups()
            for sym, sid in setups.items():
                st = self.ensure_setup(sym, sid)
                for status, merged in st.merge_book.ingest_message(message):
                    if merged.symbol and merged.symbol != sym:
                        continue
                    row = {
                        "topic": topic,
                        "status": status,
                        "exec_id": merged.exec_id,
                        "order_id": merged.order_id,
                        "symbol": merged.symbol,
                    }
                    from .hlm_live_real_store_v1 import load_real_session

                    _live_sid = sid if str(sid).endswith("-live") else f"{sid}-live"
                    _sess_doc = load_real_session(sym, _live_sid) or {}
                    owner = classify_event_ownership(
                        order_link_id=merged.order_link_id,
                        order_id=merged.order_id,
                        symbol=merged.symbol or sym,
                        active_setups=setups,
                        session_doc=_sess_doc,
                        position_idx=merged.position_idx,
                        side=merged.side,
                    )
                    try:
                        from .hlm_execution_trace_v1 import (
                            accounting_state_snapshot,
                            trace_accounting_flow,
                        )

                        trace_accounting_flow(
                            event_type="ws_ownership_verdict",
                            symbol=sym,
                            payload={
                                "path": "worker_engine",
                                "topic": topic,
                                "exec_id": merged.exec_id,
                                "merge_status": status,
                                "ownership": owner,
                                "require_full": self._require_full,
                                "order_link_id": merged.order_link_id,
                                "fast_seen": merged.fast_seen,
                                "full_seen": merged.full_seen,
                                "position_idx": merged.position_idx,
                            },
                        )
                    except Exception:
                        pass
                    if owner.get("ownership") != "accepted":
                        st.quarantine.append({**owner, "exec_id": merged.exec_id, "ts": utc_now()})
                        row["ownership"] = owner
                        try:
                            from .hlm_execution_trace_obs_v1 import REASON_UNOWNED, emit_processing_outcome

                            emit_processing_outcome(
                                reason=REASON_UNOWNED,
                                payload={
                                    "exec_id": merged.exec_id,
                                    "ownership": owner.get("ownership"),
                                    "ownership_reason": owner.get("reason"),
                                },
                                message=message,
                                symbol=sym,
                            )
                        except Exception:
                            pass
                        results.append(row)
                        continue
                    before_ledger = accounting_state_snapshot(st.accounting)
                    applied = self._try_apply(st, merged, owner["action"], status)
                    after_ledger = accounting_state_snapshot(st.accounting)
                    try:
                        from .hlm_execution_trace_obs_v1 import (
                            REASON_DUPLICATE,
                            REASON_LEDGER_NOT_APPLIED,
                            REASON_STALE,
                            emit_processing_outcome,
                        )

                        if applied == "duplicate":
                            emit_processing_outcome(
                                reason=REASON_DUPLICATE,
                                payload={"exec_id": merged.exec_id, "apply_result": applied},
                                message=message,
                                symbol=sym,
                            )
                        elif applied in ("stale_entry_link_generation", "stale_trade_generation"):
                            emit_processing_outcome(
                                reason=REASON_STALE,
                                payload={"exec_id": merged.exec_id, "apply_result": applied},
                                message=message,
                                symbol=sym,
                            )
                        elif applied != "applied":
                            emit_processing_outcome(
                                reason=REASON_LEDGER_NOT_APPLIED,
                                payload={"exec_id": merged.exec_id, "apply_result": applied},
                                message=message,
                                symbol=sym,
                            )
                    except Exception:
                        pass
                    row["ownership"] = owner
                    row["applied"] = applied
                    try:
                        from .hlm_execution_trace_v1 import trace_accounting_flow

                        trace_accounting_flow(
                            event_type="accounting_apply",
                            symbol=sym,
                            payload={
                                "path": "worker_engine",
                                "exec_id": merged.exec_id,
                                "merge_status": status,
                                "apply_result": applied,
                                "ledger_before": before_ledger,
                                "ledger_after": after_ledger,
                                "quarantine_len": len(st.quarantine),
                            },
                        )
                    except Exception:
                        pass
                    results.append(row)
        elif "position" in topic.lower():
            results.extend(self._ingest_position(message))
        elif "order" in topic.lower():
            results.extend(self._ingest_order(message))
        return results

    def _try_apply(self, st: WorkerSetupState, merged, action: str, merge_status: str) -> str:
        if self._require_full and merged.fast_seen and not merged.full_seen:
            return merge_status
        if st.accounting is None:
            st.accounting = replay_ledger([], hedge_setup_id=st.setup_id, symbol=st.symbol, data_source="WORKER")
        link = str(merged.order_link_id or "")
        from .hlm_live_real_store_v1 import load_real_session
        from .hlm_live_ws_entry_fill_v1 import parse_link_generation

        live_sid = st.setup_id if str(st.setup_id).endswith("-live") else f"{st.setup_id}-live"
        session_doc = load_real_session(st.symbol, live_sid) or {}
        oid = str(merged.order_id or "").strip()
        hedge_exit_actions = {HEDGE_OPEN_50, HEDGE_CLOSE_25, RE_HEDGE_50, HEDGE_CLOSE_REST}
        if link:
            sess_link_gen = int(session_doc.get("entry_order_link_generation") or 1)
            if action in (MAIN_LONG_OPEN, MAIN_SHORT_OPEN):
                link_gen = parse_link_generation(link)
                if link_gen is not None and link_gen != sess_link_gen:
                    return "stale_entry_link_generation"
            elif action == HEDGE_OPEN_50:
                lc = session_doc.get("hedge_lifecycle_p1hfg") or {}
                hedge_ids = _session_bound_hedge_order_ids(session_doc)
                if hedge_ids and oid and oid not in hedge_ids:
                    return "stale_entry_link_generation"
                if not hedge_ids and oid and (sess_link_gen > 1 or int(session_doc.get("trade_generation") or 1) > 1):
                    state = str(lc.get("hedge_state") or "")
                    try:
                        cum = Decimal(str(lc.get("hedge_cum_filled_qty") or "0"))
                    except Exception:
                        cum = Decimal("0")
                    if state == "HEDGE_PREPARED" and cum <= 0:
                        return "stale_entry_link_generation"
        elif oid and action in hedge_exit_actions:
            hedge_ids = _session_bound_hedge_order_ids(session_doc)
            if hedge_ids and oid not in hedge_ids:
                return "stale_entry_link_generation"
        elif oid and action in (MAIN_LONG_OPEN, MAIN_SHORT_OPEN):
            entry_row = (session_doc.get("order_map") or {}).get("live-entry") or {}
            entry_oid = str(entry_row.get("order_id") or "").strip()
            if entry_oid and entry_oid != oid:
                return "stale_entry_link_generation"
        from .hlm_live_store_v1 import load_preview, resolve_live_preview_dir

        preview_doc_gate = load_preview(st.symbol, live_sid, root=resolve_live_preview_dir())
        from .hlm_direction_config_v1 import worker_primary_direction_fill_gate

        direction_gate = worker_primary_direction_fill_gate(
            action=action,
            session_doc=session_doc,
            preview_doc=preview_doc_gate,
        )
        if not direction_gate.get("allowed"):
            try:
                from .hlm_execution_trace_v1 import trace_accounting_flow

                trace_accounting_flow(
                    event_type="worker_direction_fill_gate",
                    symbol=st.symbol,
                    payload={
                        "path": "worker_engine",
                        "action": action,
                        "exec_id": merged.exec_id,
                        "gate": direction_gate,
                    },
                )
            except Exception:
                pass
            st.quarantine.append(
                {
                    "ownership": "direction_conflict",
                    "action": action,
                    "exec_id": merged.exec_id,
                    "reason": direction_gate.get("reason"),
                    "detail": direction_gate.get("detail"),
                    "ts": utc_now(),
                }
            )
            return str(direction_gate.get("status") or "direction_conflict")
        long_before_apply = st.accounting.long_qty if st.accounting else Decimal("0")
        dedupe = st.dedupe_store()
        if not str(merged.order_id or "").strip():
            return "ignored"
        if historical_plain_exec_identity_ambiguous(
            st.fills,
            exec_id=merged.exec_id,
            order_id=merged.order_id,
        ):
            st.quarantine.append(
                {
                    "reason": "historical_plain_exec_id_ambiguous",
                    "exec_id": merged.exec_id,
                    "order_id": merged.order_id,
                    "ts": utc_now(),
                }
            )
            return "ignored"
        identity_key = composite_execution_identity(merged.exec_id, merged.order_id)
        marker_present = bool(identity_key and dedupe.seen(identity_key))
        ledger_present = bool(
            identity_key
            and any(
                accounting_fill_identity_key(f) == identity_key
                for f in (st.fills or [])
            )
        )

        def _emit_apply_dedupe(*, resolver: str, result: str, resolved: bool, extra: dict[str, Any] | None = None) -> None:
            try:
                from .hlm_execution_trace_obs_v1 import emit_dedupe_membership
                from .hlm_execution_trace_v1 import bind_trace_context

                live_sid = st.setup_id if str(st.setup_id).endswith("-live") else f"{st.setup_id}-live"
                bind_trace_context(symbol=st.symbol, live_setup_id=live_sid, exec_id=str(merged.exec_id or "") or None)
                emit_dedupe_membership(
                    exec_id=str(merged.exec_id or ""),
                    marker_present=marker_present,
                    ledger_present=ledger_present,
                    resolver=resolver,
                    result=result,
                    resolved=resolved,
                    extra={
                        "qty": format(merged.qty, "f") if merged.qty is not None else None,
                        "price": format(merged.price, "f") if merged.price is not None else None,
                        "fee": format(merged.fee, "f") if merged.fee is not None else None,
                        "fee_currency": merged.fee_currency,
                        "position_idx": merged.position_idx,
                        "order_id": merged.order_id,
                        "order_link_id": merged.order_link_id,
                        **(extra or {}),
                    },
                )
            except Exception:
                pass

        if marker_present:
            _emit_apply_dedupe(
                resolver="try_apply_marker_short_circuit",
                result="duplicate",
                resolved=bool(ledger_present),
                extra={"accounting_applied": False},
            )
            return "duplicate"
        sess_trade_gen = int(session_doc.get("trade_generation") or 1)
        if st.recorded_trade_generation is not None and st.recorded_trade_generation != sess_trade_gen:
            self._load_fills(st)
            session_doc = load_real_session(st.symbol, live_sid) or session_doc
            sess_trade_gen = int(session_doc.get("trade_generation") or 1)
            if st.recorded_trade_generation is not None and st.recorded_trade_generation != sess_trade_gen:
                sess_trade_gen = _maybe_heal_session_trade_generation_lag(st, session_doc)
                session_doc = load_real_session(st.symbol, live_sid) or session_doc
                sess_trade_gen = int(session_doc.get("trade_generation") or sess_trade_gen)
            if st.recorded_trade_generation is not None and st.recorded_trade_generation != sess_trade_gen:
                return "stale_trade_generation"
        seen = dedupe.merge_book_seen()
        for fill in st.fills:
            key = accounting_fill_identity_key(fill)
            if key:
                seen.add(key)
        from .hlm_direction_config_v1 import established_session_primary_side

        apply_primary = established_session_primary_side(session_doc)
        status = apply_merged_to_ledger(
            st.merge_book,
            merged,
            state=st.accounting,
            action=action,
            seen=seen,
            prefer_full=self._require_full,
            primary_side=apply_primary,
            ledger_fills=st.fills,
        )
        if status != "applied":
            _emit_apply_dedupe(
                resolver="try_apply_ledger_seen_union" if ledger_present else "try_apply",
                result=status,
                resolved=bool(ledger_present and status == "duplicate"),
                extra={"accounting_applied": False},
            )
        if status == "applied":
            from .hlm_execution_merge_v1 import raw_to_setup_fill
            from .hlm_order_ownership_v1 import order_belongs_to_setup
            from .hlm_position_authority_integration_v1 import resolve_trade_generation_for_live_setup

            fill = raw_to_setup_fill(
                merged,
                hedge_setup_id=st.setup_id,
                action=action,
                data_source="WORKER_WS",
                primary_side=apply_primary,
            )
            if fill:
                st.fills.append(fill)
                dedupe.mark(identity_key)
                try:
                    from .hlm_live_real_store_v1 import load_real_session

                    live_sid = st.setup_id if str(st.setup_id).endswith("-live") else f"{st.setup_id}-live"
                    sess_doc = load_real_session(st.symbol, live_sid) or {}
                    tg = sess_doc.get("trade_generation")
                    if tg is not None:
                        st.recorded_trade_generation = int(tg)
                except Exception:
                    pass
                self._persist_fills(st)
                self._publish_accounting(st)
                _emit_apply_dedupe(
                    resolver="try_apply_ledger_apply",
                    result="applied",
                    resolved=True,
                    extra={"accounting_applied": True, "persisted": True},
                )
                try:
                    from .hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir, save_real_session

                    live_sid = st.setup_id if str(st.setup_id).endswith("-live") else f"{st.setup_id}-live"
                    sess = load_real_session(st.symbol, live_sid, root=resolve_real_exec_dir()) or {}
                    from .hlm_direction_config_v1 import session_allows_short_primary_accounting_sync

                    if session_allows_short_primary_accounting_sync(sess) and st.accounting:
                        sess["accounting"] = {
                            "long_qty": format(st.accounting.long_qty, "f"),
                            "short_qty": format(st.accounting.short_qty, "f"),
                        }
                        save_real_session(sess, root=resolve_real_exec_dir())
                except Exception:
                    pass
                from .hlm_execution_merge_v1 import resolve_merged_position_idx

                side = str(merged.side or "").lower()
                idx = int(resolve_merged_position_idx(merged, action, primary_side=apply_primary) or 0)
                exec_id = str(merged.exec_id or "").strip()
                if action in (MAIN_LONG_OPEN, MAIN_SHORT_OPEN) and fill and fill.fill_price:
                    try:
                        from .hlm_live_preview_sync_v1 import persist_confirmed_ws_entry_fill
                        from .hlm_live_real_store_v1 import resolve_real_exec_dir, save_real_session
                        from .hlm_live_store_v1 import load_preview, resolve_live_preview_dir

                        live_sid = st.setup_id if str(st.setup_id).endswith("-live") else f"{st.setup_id}-live"
                        preview_doc = load_preview(st.symbol, live_sid, root=resolve_live_preview_dir())
                        persist_confirmed_ws_entry_fill(
                            symbol=st.symbol,
                            live_setup_id=live_sid,
                            fill_price=fill.fill_price,
                            order_id=merged.order_id,
                            order_link_id=merged.order_link_id,
                            preview=preview_doc,
                            preview_root=resolve_live_preview_dir(),
                            exec_root=resolve_real_exec_dir(),
                        )
                        if action == MAIN_SHORT_OPEN:
                            from .hlm_live_real_store_v1 import load_real_session
                            from .hlm_direction_config_v1 import session_allows_short_primary_accounting_sync

                            sess = load_real_session(st.symbol, live_sid, root=resolve_real_exec_dir()) or {}
                            if session_allows_short_primary_accounting_sync(sess):
                                if not sess.get("entry_submit_status"):
                                    sess["entry_submit_status"] = "ORDER_CONFIRMED"
                                if st.accounting:
                                    sess["accounting"] = {
                                        "long_qty": format(st.accounting.long_qty, "f"),
                                        "short_qty": format(st.accounting.short_qty, "f"),
                                    }
                                save_real_session(sess, root=resolve_real_exec_dir())
                    except Exception:
                        pass
                if merged.qty and idx == 1 and exec_id:
                    live_sid = st.setup_id if str(st.setup_id).endswith("-live") else f"{st.setup_id}-live"
                    setup_base = st.setup_id.replace("-live", "")
                    link = str(merged.order_link_id or "")
                    session_gen = resolve_trade_generation_for_live_setup(
                        symbol=st.symbol, live_setup_id=live_sid
                    )
                    import re

                    link_gen = None
                    if link:
                        m = re.search(r":g(\d+)$", link, re.I)
                        if m:
                            try:
                                link_gen = int(m.group(1))
                            except ValueError:
                                link_gen = None
                        elif order_belongs_to_setup(link, setup_base):
                            link_gen = 1
                    if link and not order_belongs_to_setup(link, setup_base):
                        gen = None
                    elif link_gen is not None and session_gen is not None and str(link_gen) != str(session_gen):
                        gen = None
                    elif link_gen is not None:
                        gen = link_gen
                    else:
                        gen = session_gen
                    if gen is None:
                        return status
                    obs_ts = None
                    if merged.exec_time:
                        try:
                            raw_t = int(str(merged.exec_time))
                            obs_ts = raw_t / 1000.0 if raw_t > 10_000_000_000 else float(raw_t)
                        except (TypeError, ValueError):
                            obs_ts = None
                    import time as _time

                    recv_ts = _time.time()
                    from .hlm_long_exit_evidence_v1 import (
                        record_ws_long_entry_fill,
                        record_ws_long_exit_fill,
                    )

                    if side == "sell":
                        record_ws_long_exit_fill(
                            symbol=st.symbol,
                            live_setup_id=live_sid,
                            trade_generation=gen,
                            exec_id=str(merged.exec_id or ""),
                            exit_qty=merged.qty,
                            long_qty_before=long_before_apply,
                            observation_timestamp=obs_ts,
                            received_timestamp=recv_ts,
                        )
                    elif side == "buy":
                        record_ws_long_entry_fill(
                            symbol=st.symbol,
                            live_setup_id=live_sid,
                            trade_generation=gen,
                            exec_id=str(merged.exec_id or ""),
                            entry_qty=merged.qty,
                            observation_timestamp=obs_ts,
                            received_timestamp=recv_ts,
                        )
        return status

    def _ingest_position(self, message: dict[str, Any]) -> list[dict[str, Any]]:
        import time

        from .hlm_position_authority_integration_v1 import (
            resolve_trade_generation_for_live_setup,
            update_position_authority_from_hints,
            ws_position_hint_from_normalized_row,
        )
        from hlm.exchange.bybit.websocket.private.position_events import normalize_ws_position_row

        setups = self.active_setups()
        rows = message.get("data") or []
        out: list[dict[str, Any]] = []
        if isinstance(rows, dict):
            rows = [rows]
        connection_epoch = None
        try:
            from .hlm_private_ws_readiness_v1 import readiness_from_status

            connection_epoch = readiness_from_status().get("connection_epoch")
        except Exception:
            pass
        for row_index, item in enumerate(rows):
            parsed = normalize_ws_position_row(item)
            if not parsed.get("ok"):
                try:
                    from .hlm_execution_trace_obs_v1 import (
                        REASON_PARSER_REJECTED,
                        bind_context_from_message,
                        emit_processing_outcome,
                    )

                    bind_context_from_message(message)
                    emit_processing_outcome(
                        reason=REASON_PARSER_REJECTED,
                        payload={"detail": parsed, "topic": message.get("topic")},
                        message=message,
                        data_row_index=row_index,
                    )
                except Exception:
                    pass
                continue
            sym = str(parsed["row"]["symbol"])
            setup = setups.get(sym)
            if not setup:
                try:
                    from .hlm_execution_trace_obs_v1 import (
                        REASON_UNOWNED,
                        bind_context_from_message,
                        emit_processing_outcome,
                    )

                    bind_context_from_message(message)
                    emit_processing_outcome(
                        reason=REASON_UNOWNED,
                        payload={"symbol": sym, "reason": "no_active_setup"},
                        message=message,
                        data_row_index=row_index,
                    )
                except Exception:
                    pass
                continue
            st = self.ensure_setup(sym, setup)
            idx = int(parsed["position_idx"])
            nrow = parsed["row"]
            bucket = {
                "size": nrow.get("size"),
                "avgPrice": nrow.get("avg_entry_price"),
                "entryPrice": nrow.get("avg_entry_price"),
                "side": nrow.get("side"),
                "seq": nrow.get("seq"),
            }
            prev_long = dict(st.position_long) if isinstance(st.position_long, dict) else None
            prev_short = dict(st.position_short) if isinstance(st.position_short, dict) else None
            if idx == 1:
                st.position_long = bucket
            elif idx == 2:
                st.position_short = bucket
            live_sid = st.setup_id if str(st.setup_id).endswith("-live") else f"{st.setup_id}-live"
            recv_ts = time.time()
            hint = ws_position_hint_from_normalized_row(
                parsed,
                source="ws_position",
                received_timestamp=recv_ts,
                connection_epoch=int(connection_epoch) if connection_epoch else None,
            )
            trade_gen = resolve_trade_generation_for_live_setup(symbol=sym, live_setup_id=live_sid)
            acct_hint = None
            if st.accounting:
                from .hlm_position_authority_integration_v1 import accounting_hint_from_values

                acct_hint = accounting_hint_from_values(
                    long_qty=st.accounting.long_qty,
                    short_qty=st.accounting.short_qty,
                )
            authority_bundle = update_position_authority_from_hints(
                symbol=sym,
                live_setup_id=live_sid,
                trade_generation=trade_gen,
                accounting=acct_hint,
                ws_position_hint=hint,
            )
            persist_ok = True
            persist_error: str | None = None
            try:
                from .hlm_position_authority_integration_v1 import persist_authoritative_position_authority

                persist_authoritative_position_authority(
                    symbol=sym,
                    live_setup_id=live_sid,
                    session_doc=None,
                    bundle=authority_bundle,
                    accounting=acct_hint,
                )
            except Exception as exc:
                from hlm.persistence.session_revision import RealSessionPersistError

                if isinstance(exc, RealSessionPersistError):
                    persist_ok = False
                    persist_error = str(exc)
                    authority_bundle = None
                    if idx == 1:
                        st.position_long = prev_long if prev_long is not None else {}
                    elif idx == 2:
                        st.position_short = prev_short if prev_short is not None else {}
                else:
                    raise
            out.append(
                {
                    "symbol": sym,
                    "live_setup_id": live_sid,
                    "trade_generation": authority_bundle.get("trade_generation") if isinstance(authority_bundle, dict) else trade_gen,
                    "positionIdx": idx,
                    "reconciled": persist_ok,
                    "position_authority": authority_bundle if persist_ok else None,
                    "position_authority_persist_failed": not persist_ok,
                    "position_authority_persist_error": persist_error,
                    "data_row_index": row_index,
                }
            )
            try:
                from .hlm_execution_trace_obs_v1 import bind_context_from_message, emit_debug_event
                from .hlm_execution_trace_v1 import bind_trace_context

                bind_context_from_message(message)
                bind_trace_context(physical_position_idx=idx, symbol=sym, live_setup_id=live_sid)
                emit_debug_event(
                    "ws_row_identified",
                    payload={"kind": "position", "physical_position_idx": idx, "data_row_index": row_index},
                    message=message,
                    symbol=sym,
                    live_setup_id=live_sid,
                )
            except Exception:
                pass
        return out

    def _ingest_order(self, message: dict[str, Any]) -> list[dict[str, Any]]:
        from .hlm_order_authority_integration_v1 import ingest_ws_order_message_for_sessions

        connection_epoch = None
        try:
            from .hlm_private_ws_readiness_v1 import readiness_from_status

            connection_epoch = readiness_from_status().get("connection_epoch")
        except Exception:
            pass
        return ingest_ws_order_message_for_sessions(
            message,
            connection_epoch=int(connection_epoch) if connection_epoch else None,
        )

    def _position_snapshot(self, st: WorkerSetupState) -> HlmPositionSnapshot | None:
        long_leg = parse_bybit_position_row(st.symbol, st.position_long) if st.position_long else None
        short_leg = parse_bybit_position_row(st.symbol, st.position_short) if st.position_short else None
        status = SNAPSHOT_ACTIVE if (long_leg or short_leg) else SNAPSHOT_INACTIVE
        if not long_leg and not short_leg:
            return HlmPositionSnapshot(
                hedge_setup_id=st.setup_id,
                symbol=st.symbol,
                data_source=DATA_SOURCE_EXCHANGE,
                bias=BIAS_NEUTRAL,
                snapshot_timestamp=utc_now_iso(),
                long_position=None,
                short_position=None,
                mark_price=None,
                original_main_position_qty=st.accounting.original_main_position_qty if st.accounting else None,
                snapshot_status=status,
            )
        return HlmPositionSnapshot(
            hedge_setup_id=st.setup_id,
            symbol=st.symbol,
            data_source=DATA_SOURCE_EXCHANGE,
            bias=BIAS_NEUTRAL,
            snapshot_timestamp=utc_now_iso(),
            long_position=long_leg,
            short_position=short_leg,
            mark_price=None,
            original_main_position_qty=st.accounting.original_main_position_qty if st.accounting else None,
            snapshot_status=status,
        )

    def _publish_accounting(self, st: WorkerSetupState) -> None:
        snap = self._position_snapshot(st)
        be = None
        exit_prepare: dict[str, Any] = {}
        if st.accounting:
            calc_at = utc_now()
            be = compute_combined_be(st.accounting, snap, calculated_at=calc_at)
            exit_prepare = plan_dynamic_be_exit_sync(
                symbol=st.symbol,
                setup_id=st.setup_id,
                accounting=st.accounting,
                position_snapshot=snap,
                calculated_at=calc_at,
                exit_levels={
                    "long_tp_price": format(be.price, "f") if be.price is not None else None,
                    "short_sl_price": format(be.price, "f") if be.price is not None else None,
                },
                existing_legs={},
            )
        save_worker_status(
            {
                "setup_state": {
                    st.symbol: {
                        "setup_id": st.setup_id,
                        "quarantine_count": len(st.quarantine),
                    }
                },
                "accounting_state": {
                    st.symbol: {
                        "ledger": st.accounting.to_dict() if st.accounting else {},
                        "combined_be": be.to_dict() if be else None,
                        "exit_prepare_internal": exit_prepare,
                    }
                },
            }
        )

    def reconcile_rest_positions(self, symbol: str) -> dict[str, Any]:
        from .hlm_bybit_readonly_v1 import fetch_positions

        setups = self.active_setups()
        sid = setups.get(symbol.upper())
        if not sid:
            return {"ok": False, "reason": "no_setup"}
        st = self.ensure_setup(symbol, sid)
        pos = fetch_positions(symbol)
        for row in pos.get("long") or []:
            st.position_long = row
        for row in pos.get("short") or []:
            st.position_short = row
        save_worker_status({"last_reconciliation_at": utc_now()})
        return {"ok": True, "symbol": symbol.upper()}

    def snapshot_for_dashboard(self) -> dict[str, Any]:
        setups = self.active_setups()
        accounting = {}
        for sym, sid in setups.items():
            st = self.ensure_setup(sym, sid)
            snap = self._position_snapshot(st)
            be = compute_combined_be(st.accounting, snap, calculated_at=utc_now()) if st.accounting else None
            accounting[sym] = {
                "setup_id": sid,
                "accounting": st.accounting.to_dict() if st.accounting else {},
                "combined_be": be.to_dict() if be else None,
                "quarantine_count": len(st.quarantine),
            }
        return {"setups": setups, "accounting": accounting}


def _session_exchange_flat_confirmed(session_doc: dict[str, Any], executor: Any | None, symbol: str) -> bool:
    """True only when REST (or bundled snapshot) shows flat book with no open orders."""
    if session_doc.get("entry_submit_inflight") or session_doc.get("entry_amend_inflight"):
        return False
    if executor is not None and hasattr(executor, "reconcile_positions"):
        try:
            from .hlm_live_flat_position_reconcile_v1 import assess_flat_release_eligibility, build_flat_reconcile_snapshot

            snap = build_flat_reconcile_snapshot(
                symbol=symbol,
                live_setup_id=str(session_doc.get("live_setup_id") or ""),
                session=session_doc,
            )
            if snap.get("ok"):
                from .hlm_live_flat_position_reconcile_v1 import _resolve_position_authority
                from .hlm_position_authority_v1 import read_position_authority_bundle

                live_sid = str(session_doc.get("live_setup_id") or "")
                pa = _resolve_position_authority(session_doc, symbol=symbol, live_setup_id=live_sid) or read_position_authority_bundle(
                    symbol=symbol,
                    live_setup_id=live_sid,
                    trade_generation=session_doc.get("trade_generation"),
                )
                acct = None
                try:
                    base = live_sid.replace("-live", "")
                    eng = HlmWorkerEngine()
                    st = eng.ensure_setup(symbol, base)
                    eng._load_fills(st)
                    if st.accounting:
                        acct = {
                            "long_qty": format(st.accounting.long_qty, "f"),
                            "short_qty": format(st.accounting.short_qty, "f"),
                        }
                except Exception:
                    acct = None
                return bool(
                    assess_flat_release_eligibility(
                        session=session_doc,
                        exchange_snapshot=snap,
                        position_authority=pa,
                        worker_accounting=acct,
                    ).get("ok")
                )
        except Exception:
            pass
    status = str(session_doc.get("entry_submit_status") or "")
    return status == "ENTRY_POSITION_FLAT_RECONCILED" and not session_doc.get("real_session_active")


def worker_accounting_safe_to_retire(
    session_doc: dict[str, Any],
    *,
    executor: Any | None = None,
    symbol: str | None = None,
) -> bool:
    sym = (symbol or str(session_doc.get("symbol") or "")).upper()
    if not sym:
        return False
    if session_doc.get("entry_submit_inflight"):
        return False
    if session_doc.get("real_session_active") and session_doc.get("pending_entry_session_active"):
        return False
    if _session_exchange_flat_confirmed(session_doc, executor, sym):
        return True
    if not session_doc.get("real_session_active"):
        return True
    if executor is not None:
        return _session_exchange_flat_confirmed(session_doc, executor, sym)
    return False


def _worker_ledger_has_stale_positions(st: WorkerSetupState) -> bool:
    if st.fills:
        return True
    if st.accounting is None:
        return False
    return st.accounting.long_qty > 0 or st.accounting.short_qty > 0


def _worker_ledger_matches_disk(engine: HlmWorkerEngine, st: WorkerSetupState) -> bool:
    path = engine._ledger_path(st.setup_id)
    if not path.is_file():
        return not st.fills and st.recorded_trade_generation is None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, ValueError):
        return False
    disk_fills = raw.get("fills") or []
    if len(disk_fills) != len(st.fills):
        return False
    disk_tg = raw.get("trade_generation")
    disk_gen = int(disk_tg) if disk_tg is not None else None
    return disk_gen == st.recorded_trade_generation


def persist_monotonic_session_trade_generation(
    session_doc: dict[str, Any],
    trade_generation: int,
    *,
    root: Path | None = None,
) -> dict[str, Any]:
    """Write monotonic trade_generation to durable session; fail closed on persist errors."""
    sym = str(session_doc.get("symbol") or "").upper()
    live_sid = str(session_doc.get("live_setup_id") or "")
    if not sym or not live_sid:
        return {"ok": False, "reason": "session_incomplete"}
    target = int(trade_generation)
    mem_prior = int(session_doc.get("trade_generation") or 0)
    try:
        from hlm.persistence.session_revision import RealSessionPersistError

        from .hlm_live_real_store_v1 import (
            load_real_session,
            mutate_real_session,
            resolve_real_exec_dir,
            session_path,
        )

        root = root or resolve_real_exec_dir()
        path = session_path(sym, live_sid, root=root)
        if path.is_file():
            try:
                probe = load_real_session(sym, live_sid, root=root)
            except Exception as exc:
                return {"ok": False, "reason": "session_unreadable_or_corrupt", "detail": str(exc)}
            if probe is None:
                return {"ok": False, "reason": "session_unreadable_or_corrupt"}
        elif not isinstance(session_doc, dict) or not session_doc:
            return {"ok": False, "reason": "session_missing_on_disk"}

        def mutator(doc: dict[str, Any]) -> None:
            disk_prior = int(doc.get("trade_generation") or 0)
            new_gen = max(disk_prior, target, mem_prior)
            if new_gen < disk_prior:
                raise RealSessionPersistError("trade_generation_regression_blocked")
            doc["trade_generation"] = new_gen

        updated = mutate_real_session(
            sym,
            live_sid,
            mutator,
            root=root,
            base_doc=dict(session_doc),
        )
        new_gen = int(updated.get("trade_generation") or target)
        if isinstance(session_doc, dict):
            session_doc.clear()
            session_doc.update(updated)
        if new_gen == mem_prior and path.is_file():
            disk_prior = int((load_real_session(sym, live_sid, root=root) or {}).get("trade_generation") or 0)
            if new_gen == disk_prior == mem_prior:
                return {"ok": True, "skipped": True, "trade_generation": new_gen, "session": updated}
        return {"ok": True, "trade_generation": new_gen, "session": updated}
    except RealSessionPersistError as exc:
        session_doc["trade_generation"] = mem_prior if mem_prior else session_doc.get("trade_generation")
        return {"ok": False, "reason": str(exc).replace(" ", "_") or "trade_generation_persist_blocked"}
    except Exception as exc:
        session_doc["trade_generation"] = mem_prior if mem_prior else session_doc.get("trade_generation")
        return {"ok": False, "reason": "session_trade_generation_persist_failed", "detail": str(exc)}


def _maybe_heal_session_trade_generation_lag(
    st: WorkerSetupState,
    session_doc: dict[str, Any],
) -> int:
    """When worker ledger generation advanced but session doc lagged, promote session monotonically."""
    expected = int(session_doc.get("trade_generation") or 1)
    ledger_gen = st.recorded_trade_generation
    if ledger_gen is None or ledger_gen <= expected:
        return expected
    if _worker_ledger_has_stale_positions(st) or st.fills:
        return expected
    acct = st.accounting
    if acct is not None and (acct.long_qty > 0 or acct.short_qty > 0):
        return expected
    healed = persist_monotonic_session_trade_generation(session_doc, int(ledger_gen))
    if healed.get("ok"):
        return int(healed.get("trade_generation") or ledger_gen)
    return expected


def _session_ready_for_pre_entry_ledger_retire(session_doc: dict[str, Any]) -> bool:
    from .hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS
    from .hlm_live_pending_entry_v1 import pending_entry_session_active

    if session_doc.get("entry_submit_inflight") or session_doc.get("entry_amend_inflight"):
        return False
    if session_doc.get("entry_terminal_reconcile_required"):
        return False
    if session_doc.get("real_session_active"):
        return False
    if pending_entry_session_active(session_doc):
        return False
    status = str(session_doc.get("entry_submit_status") or "")
    from .hlm_historical_session_retirement_v1 import HISTORICAL_INCOMPLETE_ACCOUNTING_STATUS

    return status in (FLAT_RECONCILE_STATUS, HISTORICAL_INCOMPLETE_ACCOUNTING_STATUS)


def _merge_pre_entry_session_identity(
    session_doc: dict[str, Any] | None,
    *,
    symbol: str,
    live_setup_id: str,
) -> dict[str, Any] | None:
    """Attach canonical REAL session identity; fail closed on disk vs context mismatch."""
    sym = str(symbol or "").upper()
    sid = str(live_setup_id or "")
    if not sym or not sid:
        return None
    doc = dict(session_doc or {})
    disk_sym = str(doc.get("symbol") or "").upper()
    disk_sid = str(doc.get("live_setup_id") or "")
    if disk_sym and disk_sym != sym:
        return None
    if disk_sid and disk_sid != sid:
        return None
    doc["symbol"] = sym
    doc["live_setup_id"] = sid
    return doc


def synchronize_worker_trade_generation_for_new_entry(
    session_doc: dict[str, Any],
    *,
    symbol: str,
    live_setup_id: str,
    executor: Any | None = None,
    authoritative_session_generation: int | None = None,
) -> dict[str, Any]:
    """Align worker recorded_trade_generation with session; empty ledger still requires sync."""
    caller_session = session_doc
    merged = _merge_pre_entry_session_identity(
        session_doc,
        symbol=symbol,
        live_setup_id=live_setup_id,
    )
    if merged is None:
        disk_sym = str((session_doc or {}).get("symbol") or "").upper()
        disk_sid = str((session_doc or {}).get("live_setup_id") or "")
        canon_sym = str(symbol or "").upper()
        canon_sid = str(live_setup_id or "")
        if not canon_sym or not canon_sid:
            return {"ok": False, "blocked": True, "reason": "session_incomplete"}
        if (disk_sym and disk_sym != canon_sym) or (disk_sid and disk_sid != canon_sid):
            return {"ok": False, "blocked": True, "reason": "session_identity_mismatch"}
        return {"ok": False, "blocked": True, "reason": "session_incomplete"}
    session_doc = merged
    sym = str(session_doc.get("symbol") or "").upper()
    live_sid = str(session_doc.get("live_setup_id") or "")
    base = live_sid.replace("-live", "")
    engine = HlmWorkerEngine()
    engine._require_full = True
    st = engine.ensure_setup(sym, base)
    engine._load_fills(st)
    if not _worker_ledger_matches_disk(engine, st):
        engine._load_fills(st)
    if not _worker_ledger_matches_disk(engine, st):
        return {"ok": False, "blocked": True, "reason": "worker_ledger_state_divergent"}

    expected = int(session_doc.get("trade_generation") or 1)
    if authoritative_session_generation is not None:
        expected = int(authoritative_session_generation)
    ledger_gen = st.recorded_trade_generation
    has_stale = _worker_ledger_has_stale_positions(st)

    if has_stale or (ledger_gen is not None and ledger_gen != expected):
        if not worker_accounting_safe_to_retire(session_doc, executor=executor, symbol=sym):
            return {"ok": False, "blocked": True, "reason": "retire_not_safe"}
        target_gen = expected
        if (
            authoritative_session_generation is None
            and ledger_gen is not None
            and target_gen <= ledger_gen
        ):
            target_gen = ledger_gen + 1
        persist = persist_monotonic_session_trade_generation(session_doc, target_gen)
        if not persist.get("ok"):
            return {
                "ok": False,
                "blocked": True,
                "reason": persist.get("reason") or "session_trade_generation_persist_failed",
            }
        target_gen = int(persist.get("trade_generation") or target_gen)
        authoritative = persist.get("session")
        if isinstance(caller_session, dict) and isinstance(authoritative, dict):
            caller_session.clear()
            caller_session.update(authoritative)
        retired = engine.retire_setup_trade_state(
            st,
            trade_generation=target_gen,
            reason="pre_entry_stale_ledger_retire" if has_stale else "pre_entry_generation_sync",
        )
        return {"ok": True, "retired": True, "trade_generation": target_gen, **retired}

    if ledger_gen is None and not st.fills:
        st.recorded_trade_generation = expected
        engine._persist_fills(st)

    ensure_worker_accounting_matches_session(engine, st, session_doc, executor=executor)
    st = engine.ensure_setup(sym, base)
    if st.recorded_trade_generation != expected:
        return {"ok": False, "blocked": True, "reason": "worker_generation_sync_failed"}

    return {
        "ok": True,
        "skipped": True,
        "reason": "ledger_clean",
        "trade_generation": expected,
        "recorded_trade_generation": st.recorded_trade_generation,
    }


def reconcile_stale_worker_accounting_before_new_entry(
    session_doc: dict[str, Any],
    *,
    symbol: str,
    live_setup_id: str,
    long_qty: Decimal,
    short_qty: Decimal,
    open_orders: list[dict[str, Any]] | None = None,
    executor: Any | None = None,
) -> dict[str, Any]:
    """Before the first entry write of a new trade, clear prior-trade worker ledger when book is flat."""
    merged = _merge_pre_entry_session_identity(
        session_doc,
        symbol=symbol,
        live_setup_id=live_setup_id,
    )
    if merged is None:
        disk_sym = str((session_doc or {}).get("symbol") or "").upper()
        disk_sid = str((session_doc or {}).get("live_setup_id") or "")
        canon_sym = str(symbol or "").upper()
        canon_sid = str(live_setup_id or "")
        if not canon_sym or not canon_sid:
            return {"ok": False, "blocked": True, "reason": "session_incomplete"}
        if (disk_sym and disk_sym != canon_sym) or (disk_sid and disk_sid != canon_sid):
            return {"ok": False, "blocked": True, "reason": "session_identity_mismatch"}
        return {"ok": False, "blocked": True, "reason": "session_incomplete"}
    session_doc = merged
    sym = str(session_doc.get("symbol") or "").upper()
    live_sid = str(session_doc.get("live_setup_id") or "")
    if not _session_ready_for_pre_entry_ledger_retire(session_doc):
        return {"ok": True, "skipped": True, "reason": "session_not_flat_for_pre_entry"}

    from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
    from .hlm_live_entry_dedup_v1 import matching_setup_open_orders
    from .hlm_live_flat_position_reconcile_v1 import assess_flat_release_eligibility

    entry_row = dict((session_doc.get("order_map") or {}).get(LIVE_ENTRY_REF) or {})
    orders = list(open_orders or [])
    matched = matching_setup_open_orders(orders, setup_id=live_sid, entry_row=entry_row)
    exchange_snapshot = {
        "ok": True,
        "symbol": sym,
        "long_qty": float(long_qty),
        "short_qty": float(short_qty),
        "open_orders_total": len(orders),
        "entry_open_matches": len(matched),
    }
    elig = assess_flat_release_eligibility(session=session_doc, exchange_snapshot=exchange_snapshot)
    if not elig.get("ok"):
        return {
            "ok": False,
            "blocked": True,
            "reason": elig.get("reason") or "exchange_not_flat_for_new_entry",
            "exchange_snapshot": exchange_snapshot,
        }

    base = live_sid.replace("-live", "")
    engine = HlmWorkerEngine()
    engine._require_full = True
    st = engine.ensure_setup(sym, base)
    engine._load_fills(st)
    if not _worker_ledger_matches_disk(engine, st):
        engine._load_fills(st)
    if not _worker_ledger_matches_disk(engine, st):
        return {"ok": False, "blocked": True, "reason": "worker_ledger_state_divergent"}

    return synchronize_worker_trade_generation_for_new_entry(
        session_doc,
        symbol=sym,
        live_setup_id=live_sid,
        executor=executor,
    )


def ensure_worker_accounting_matches_session(
    engine: HlmWorkerEngine,
    st: WorkerSetupState,
    session_doc: dict[str, Any],
    *,
    executor: Any | None = None,
) -> dict[str, Any] | None:
    """Retire stale ledger when session trade_generation advanced after flat reconcile."""
    expected = int(session_doc.get("trade_generation") or 1)
    ledger_gen = st.recorded_trade_generation
    if ledger_gen is not None and ledger_gen > expected:
        if not _worker_ledger_has_stale_positions(st) and not st.fills:
            acct = st.accounting
            if acct is None or (acct.long_qty <= 0 and acct.short_qty <= 0):
                healed = persist_monotonic_session_trade_generation(session_doc, int(ledger_gen))
                if healed.get("ok"):
                    return None
        return None
    if ledger_gen == expected:
        if (
            _worker_ledger_has_stale_positions(st)
            and _session_ready_for_pre_entry_ledger_retire(session_doc)
            and worker_accounting_safe_to_retire(session_doc, executor=executor, symbol=st.symbol)
        ):
            return engine.retire_setup_trade_state(
                st,
                trade_generation=expected,
                reason="stale_ledger_flat_session",
            )
        return None
    if ledger_gen is None and not st.fills:
        st.recorded_trade_generation = expected
        engine._persist_fills(st)
        return None
    if ledger_gen != expected or (ledger_gen is None and st.fills):
        if not worker_accounting_safe_to_retire(session_doc, executor=executor, symbol=st.symbol):
            return None
        return engine.retire_setup_trade_state(
            st,
            trade_generation=expected,
            reason="trade_generation_mismatch",
        )
    return None


def maybe_correct_phantom_worker_short(
    engine: HlmWorkerEngine,
    st: WorkerSetupState,
    session_doc: dict[str, Any],
    *,
    executor: Any | None,
) -> bool:
    """Replay ledger without hedge legs when exchange short is zero but worker still shows short."""
    if st.accounting is None or st.accounting.short_qty <= 0:
        return False
    lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
    if lc.get("hedge_state") in ("HEDGE_FILLED", "HEDGE_TRIGGERED", "HEDGE_PENDING"):
        return False
    omap = session_doc.get("order_map") or {}
    if any(str(k).startswith("ll-") for k in omap):
        return False
    if executor is None or not hasattr(executor, "reconcile_positions"):
        return False
    try:
        from .hlm_reconcile_positions_normalize_v1 import normalize_reconcile_positions_bundle

        raw = executor.reconcile_positions(symbol=st.symbol)
        norm = normalize_reconcile_positions_bundle(raw if isinstance(raw, dict) else {"ok": True, "positions": raw})
    except Exception:
        return False
    if not norm.get("ok"):
        return False
    rest_short = Decimal(str(norm.get("short_qty") or "0"))
    if rest_short > 0:
        return False
    from .hlm_setup_actions_v1 import HEDGE_CLOSE_25, HEDGE_OPEN_50, RE_HEDGE_50

    hedge_actions = {HEDGE_OPEN_50, HEDGE_CLOSE_25, RE_HEDGE_50}
    kept = [f for f in st.fills if f.action not in hedge_actions]
    if len(kept) == len(st.fills):
        return False
    st.fills = kept
    st.accounting = replay_ledger(kept, hedge_setup_id=st.setup_id, symbol=st.symbol, data_source="WORKER")
    engine._persist_fills(st)
    engine._publish_accounting(st)
    return True


def retire_worker_trade_for_completed_session(
    session_doc: dict[str, Any],
    *,
    reason: str,
    executor: Any | None = None,
) -> dict[str, Any] | None:
    sym = str(session_doc.get("symbol") or "").upper()
    live_sid = str(session_doc.get("live_setup_id") or "")
    if not sym or not live_sid:
        return None
    base = live_sid.replace("-live", "")
    if not worker_accounting_safe_to_retire(session_doc, executor=executor, symbol=sym):
        return {"ok": False, "skipped": True, "reason": "retire_not_safe"}
    engine = HlmWorkerEngine()
    engine._require_full = True
    st = engine.ensure_setup(sym, base)
    trade_gen = int(session_doc.get("trade_generation") or 1)
    return engine.retire_setup_trade_state(st, trade_generation=trade_gen, reason=reason)