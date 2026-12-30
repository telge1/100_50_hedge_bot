"""HLM LIVE REAL session — gated Bybit submit/cancel with audit (no auto-start in CI)."""

from __future__ import annotations

import copy
from decimal import Decimal
from typing import Any

from .hlm_hedge_schema_v1 import HlmHedgeValidationError
from .hlm_live_conditional_prepare_v1 import (
    prepare_main_long_open,
    prepare_main_short_open,
)
from .hlm_direction_config_v1 import primary_side_from_preview
from .hlm_live_drawing_ref_v1 import resolve_preview_line
from .hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot
from .hlm_live_hedge_line_drag_sync_v1 import prepare_hedge_line_cancel_replace
from .hlm_live_order_prepare_v1 import (
    exchange_snapshot_for_preview,
    patch_preview_limit_price_after_amend,
    rebuild_order_preparation,
)
from .hlm_live_p6_real_gate_v1 import real_execution_armed
from .hlm_live_real_audit_v1 import append_audit_event
from .hlm_live_real_execution_v1 import HlmLiveRealExecutor
from .hlm_live_real_store_v1 import (
    HlmSessionRevisionStaleError,
    load_real_session,
    persist_real_session_patch,
    save_real_session,
)
from .hlm_live_store_v1 import load_preview, save_preview
from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF, run_deferred_submissions
from .hlm_live_entry_submit_v1 import (
    classify_entry_submit,
    entry_allows_live_session,
    sanitize_exchange_error,
)
from .hlm_live_pending_entry_v1 import (
    limit_entry_exchange_accepted,
    pending_entry_session_active,
)
from .hlm_symbol_guard_env_v1 import ensure_symbol_guard_env_defaults
from .hlm_live_entry_dedup_v1 import (
    assess_entry_start_dedup,
    prune_failed_entry_mapping,
    start_block_audit_payload,
)
from .hlm_live_worker_queue_v1 import serialized_setup
from .hlm_exit_state_v1 import init_real_exit_state_from_preview


def _user_confirmed_adopt(body: dict[str, Any] | None) -> bool:
    if not body:
        return False
    raw = body.get("adopt_existing_long_confirmed")
    if raw is True:
        return bool(body.get("user_confirm_adopt") is True)
    return False


def _confirmed_snapshot_fingerprint(confirmed: dict[str, Any] | None) -> tuple[Any, ...] | None:
    if not confirmed:
        return None
    return (
        str(confirmed.get("status") or ""),
        confirmed.get("trade_generation"),
        str(confirmed.get("ledger_revision") or ""),
        str(confirmed.get("position_revision") or ""),
        str(confirmed.get("long_qty") or ""),
        str(confirmed.get("short_qty") or ""),
    )


def _priority_hedge_confirmed_snapshot_reuse_eligible(
    *,
    session_doc: dict[str, Any],
    body: dict[str, Any],
    symbol: str,
    live_setup_id: str,
) -> bool:
    """Reuse post-fill confirmed snapshot on priority hedge submit only when complete and still current."""
    if not body.get("priority_hedge_dispatch"):
        return False
    from .hlm_central_post_fill_reconcile_v1 import confirmed_snapshot

    confirmed = confirmed_snapshot(session_doc)
    if not confirmed:
        return False
    sym = symbol.upper()
    if str(confirmed.get("symbol") or sym).upper() != sym:
        return False
    if str(confirmed.get("live_setup_id") or live_setup_id) != live_setup_id:
        return False
    if confirmed.get("trade_generation") != session_doc.get("trade_generation"):
        return False
    if list(confirmed.get("pending_execution_ids") or []):
        return False
    if list(confirmed.get("reconciliation_blockers") or []):
        return False
    if session_doc.get("opening_writes_blocked"):
        return False
    reuse = body.get("exchange_snapshot_reuse")
    if not isinstance(reuse, dict) or "open_orders" not in reuse:
        return False
    from .hlm_direction_config_v1 import established_session_primary_side

    primary_side = established_session_primary_side(session_doc)
    primary_qty_key = f"{primary_side}_qty"
    probe = body.get(f"confirmed_{primary_side}_qty")
    if probe is not None:
        try:
            if Decimal(str(probe)) != Decimal(str(confirmed.get(primary_qty_key) or "0")):
                return False
        except Exception:
            return False
    ledger_probe = body.get("confirmed_ledger_revision")
    if ledger_probe is not None and str(ledger_probe) != str(confirmed.get("ledger_revision") or ""):
        return False
    if Decimal(str(confirmed.get(primary_qty_key) or "0")) <= 0:
        return False
    return True


def _exchange_snapshot_body_from_confirmed_submit(
    *,
    session_doc: dict[str, Any],
    body: dict[str, Any],
) -> dict[str, Any]:
    from .hlm_central_post_fill_reconcile_v1 import confirmed_snapshot

    confirmed = confirmed_snapshot(session_doc)
    if not confirmed:
        raise ValueError("confirmed_snapshot_required")
    reuse = dict(body.get("exchange_snapshot_reuse") or {})
    from .hlm_direction_config_v1 import established_session_primary_side

    long_q = confirmed.get("long_qty")
    primary_q = confirmed.get(f"{established_session_primary_side(session_doc)}_qty")
    variant = str(
        reuse.get("variant")
        or ("B" if Decimal(str(primary_q or "0")) > 0 else "A")
    )
    return {
        "data_source": "CONFIRMED_POSITION_SNAPSHOT",
        "variant": variant,
        "long_qty": long_q,
        "short_qty": confirmed.get("short_qty"),
        "long_avg": confirmed.get("long_avg"),
        "short_avg": confirmed.get("short_avg"),
        "open_orders": list(reuse.get("open_orders") or []),
    }


def _hedge_open_submit_blocked_without_confirmed_primary(
    *,
    snap: Any,
    preview: dict[str, Any] | None,
    session_doc: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Opening hedge / re-hedge line submit requires confirmed primary leg (direction-aware)."""
    from .hlm_direction_config_v1 import primary_side_from_preview

    merged: dict[str, Any] = {}
    if session_doc:
        merged.update(session_doc)
    if preview:
        merged.update(preview)
    if primary_side_from_preview(merged) == "short":
        if snap.short_qty <= 0:
            return {
                "ok": False,
                "blocked": True,
                "reason": "no_confirmed_short",
                "safety": "hedge_open_forbidden_without_confirmed_short_primary",
                "actual_exchange_writes": 0,
            }
    elif snap.long_qty <= 0:
        return {
            "ok": False,
            "blocked": True,
            "reason": "no_confirmed_long",
            "safety": "hedge_open_forbidden_without_long",
            "actual_exchange_writes": 0,
        }
    return None


def _positions_to_snapshot_body(
    *,
    reconcile: dict[str, Any],
    symbol: str,
    primary_side: str = "long",
) -> dict[str, Any]:
    long_qty = Decimal("0")
    short_qty = Decimal("0")
    long_avg: str | None = None
    short_avg: str | None = None
    positions = reconcile.get("positions")
    if isinstance(positions, dict) and positions.get("ok"):
        rows = list(positions.get("long") or []) + list(positions.get("short") or [])
    else:
        rows = list(positions or []) if isinstance(positions, list) else []
    for row in rows:
        if str(row.get("symbol") or "").upper() not in ("", symbol.upper()):
            continue
        idx = int(row.get("positionIdx") or row.get("position_idx") or 0)
        size = Decimal(str(row.get("size") or row.get("qty") or "0"))
        if idx == 1 and size > 0:
            long_qty = size
            long_avg = str(row.get("avgPrice") or row.get("avg_price") or "") or None
        if idx == 2 and size > 0:
            short_qty = size
            short_avg = str(row.get("avgPrice") or row.get("avg_price") or "") or None
    return {
        "data_source": "EXCHANGE_RECONCILE",
        "variant": "B" if (
            short_qty if primary_side == "short" else long_qty
        ) > 0 else "A",
        "long_qty": format(long_qty, "f"),
        "short_qty": format(short_qty, "f"),
        "long_avg": long_avg,
        "short_avg": short_avg,
        "open_orders": [],
    }


class HlmLiveRealSession:
    def __init__(
        self,
        *,
        symbol: str,
        live_setup_id: str,
        preview: dict[str, Any],
        preview_root,
        exec_root=None,
        audit_root=None,
        executor: HlmLiveRealExecutor | None = None,
    ) -> None:
        self.symbol = symbol.upper()
        self.live_setup_id = live_setup_id
        self.preview = preview
        self.preview_root = preview_root
        self.exec_root = exec_root
        self.audit_root = audit_root
        self.base_setup_id = live_setup_id.replace("-live", "")
        self.executor = executor or HlmLiveRealExecutor()
        self._order_map: dict[str, dict[str, str]] = {}

    @classmethod
    def open(cls, symbol: str, live_setup_id: str, *, preview_root) -> "HlmLiveRealSession":
        from .hlm_live_real_store_v1 import resolve_real_exec_dir

        preview = load_preview(symbol, live_setup_id, root=preview_root)
        if not preview:
            raise HlmHedgeValidationError("no live preview")
        exec_root = resolve_real_exec_dir()
        sess_doc = load_real_session(symbol, live_setup_id, root=exec_root) or {}
        inst = cls(
            symbol=symbol,
            live_setup_id=live_setup_id,
            preview=preview,
            preview_root=preview_root,
            exec_root=exec_root,
        )
        inst._order_map = dict(sess_doc.get("order_map") or {})
        return inst

    def _audit(self, event_type: str, **fields: Any) -> None:
        append_audit_event(
            symbol=self.symbol,
            live_setup_id=self.live_setup_id,
            event_type=event_type,
            payload=fields,
            root=self.audit_root,
        )

    def _rebuild_body(self, body: dict[str, Any] | None) -> dict[str, Any]:
        merged = dict(body or {})
        merged.setdefault("readiness_variant", (self.preview.get("readiness") or {}).get("variant") or "B")
        if self.preview.get("exchange_snapshot_ref"):
            merged.setdefault("exchange_snapshot", self.preview.get("exchange_snapshot_ref"))
        doc = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or {}
        if doc.get("hedge_close_25_fill_confirmed"):
            merged["mock_close_25_confirmed"] = True
        return merged

    @staticmethod
    def _merge_order_map_with_disk(disk_map: dict[str, Any], memory_map: dict[str, Any]) -> dict[str, Any]:
        merged = dict(disk_map or {})
        for ref, row in (memory_map or {}).items():
            if isinstance(row, dict) and isinstance(merged.get(ref), dict):
                omap_row = dict(merged[ref])
                omap_row.update(row)
                merged[ref] = omap_row
            else:
                merged[ref] = row
        return merged

    def _persist(self, *, real_session_active: bool | None = None) -> None:
        doc = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or {
            "symbol": self.symbol,
            "live_setup_id": self.live_setup_id,
            "setup_id": self.base_setup_id,
        }
        doc["order_map"] = self._merge_order_map_with_disk(
            dict(doc.get("order_map") or {}),
            dict(self._order_map or {}),
        )
        doc["real_session_active"] = (
            bool(real_session_active) if real_session_active is not None else doc.get("real_session_active")
        )
        doc["preview_revision"] = self.preview.get("revision")
        save_real_session(doc, root=self.exec_root)
        save_preview(self.preview, root=self.preview_root)

    def reconcile_exchange_snapshot(self) -> LiveExchangeSnapshot:
        """Exchange position reconcile for qty/variant only — never inject limit_price as Last/Mark."""
        rec = self.executor.reconcile_positions(symbol=self.symbol)
        body = _positions_to_snapshot_body(
            reconcile=rec,
            symbol=self.symbol,
            primary_side=primary_side_from_preview(self.preview),
        )
        q0 = Decimal(str((self.preview.get("strategy") or {}).get("planned_long_qty") or "0"))
        snap = exchange_snapshot_for_preview(self.preview, {"exchange_snapshot": body, "readiness_variant": body["variant"]})
        self.preview["exchange_snapshot_ref"] = body
        return snap

    def execute_start(self, *, body: dict[str, Any] | None = None) -> dict[str, Any]:
        if not real_execution_armed():
            return {"ok": False, "blocked": True, "reason": "real_execution_locked", "actual_exchange_writes": 0}
        body = body or {}
        if not _user_confirmed_adopt(body) and not body.get("user_confirmed_real_start"):
            return {
                "ok": False,
                "blocked": True,
                "reason": "user_confirm_required",
                "actual_exchange_writes": 0,
            }
        from .hlm_live_entry_preparation_v1 import entry_only_start_confirmed, is_entry_only_preview

        if is_entry_only_preview(self.preview) and not entry_only_start_confirmed(body):
            return {
                "ok": False,
                "blocked": True,
                "reason": "entry_only_hedge_confirm_required",
                "actual_exchange_writes": 0,
            }
        with serialized_setup(self.symbol, self.live_setup_id):
            from fixed_cycle_hedge_bot.hlm_symbol_execution_guard_v1 import write_guard_symbol
            from .hlm_live_start_timing_v1 import current_start_timing

            st = current_start_timing()
            if st:
                st.mark("lock_acquired")

            ensure_symbol_guard_env_defaults()
            prior = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or {}
            self._order_map = dict(prior.get("order_map") or {})
            open_rows: list[dict[str, Any]] = []
            om = None
            try:
                om = self.executor._om_or_load()
                open_rows = list(om.fetch_open_orders(self.symbol, category="linear") or [])
                if st:
                    st.note_rest_read(1)
                    st.mark("fresh_exchange_preflight")
            except Exception:
                open_rows = list((self.preview.get("exchange_snapshot_ref") or {}).get("open_orders") or [])
            force_snap = bool((body or {}).get("force_exchange_snapshot"))
            ref_snap = self.preview.get("exchange_snapshot_ref") or {}
            if not force_snap and ref_snap.get("variant") and (ref_snap.get("positions") or ref_snap.get("open_orders")):
                if open_rows and not ref_snap.get("open_orders"):
                    ref_snap = {**ref_snap, "open_orders": open_rows}
                q0 = Decimal(str((self.preview.get("strategy") or {}).get("planned_long_qty") or "0"))
                snap = exchange_snapshot_for_preview(
                    self.preview,
                    {"exchange_snapshot": ref_snap, "readiness_variant": ref_snap.get("variant") or "A"},
                )
            else:
                snap = self.reconcile_exchange_snapshot()
                if not open_rows:
                    try:
                        if om is None:
                            om = self.executor._om_or_load()
                        open_rows = list(om.fetch_open_orders(self.symbol, category="linear") or [])
                    except Exception:
                        open_rows = list((self.preview.get("exchange_snapshot_ref") or {}).get("open_orders") or [])
            primary_side = primary_side_from_preview(self.preview)
            primary_qty = (
                snap.short_qty if primary_side == "short" else snap.long_qty
            )
            dedup = assess_entry_start_dedup(
                prior,
                setup_id=self.live_setup_id,
                open_orders=open_rows,
                long_qty=primary_qty,
            )
            if dedup.get("blocked"):
                payload = start_block_audit_payload(dedup)
                self._audit("start_blocked", **payload)
                return {**dedup, "exchange_snapshot": snap.to_dict()}
            if dedup.get("prune_orphan_mapping"):
                removed = dict(self._order_map.pop(LIVE_ENTRY_REF, {}) or {})
                if removed:
                    self._audit(
                        "orphan_entry_mapping_pruned",
                        removed_mapping=removed,
                        execution_stage="session_dedup",
                        actual_exchange_writes=0,
                    )
            adopt = _user_confirmed_adopt(body)
            from .hlm_live_real_clean_start_v1 import (
                capture_clean_start_disk_observation_anchor,
                clear_clean_start_worker_sync_unresolved,
                parse_worker_sync_marker,
                persist_automatic_clean_start_session,
                prepare_automatic_clean_start_for_real_trade,
                transition_worker_sync_marker_to_failed,
                validate_disk_against_execution_baseline,
                verify_worker_generation_after_sync,
                worker_sync_marker_blocks_dependent,
            )
            from .hlm_live_real_clean_start_obs_v1 import (
                obs_baseline_revalidation,
                obs_entry_dispatch,
                obs_exit_reset_finished,
                obs_exit_reset_started,
                obs_ledger_retirement,
                obs_preflight_anchor_captured,
                obs_preview_exit_init,
                obs_recovery_marker_cleared,
                obs_recovery_resumed,
                obs_worker_sync_finished,
                obs_worker_sync_started,
            )
            from hlm.persistence.session_revision import RealSessionPersistError

            correlation_id = str((body or {}).get("correlation_id") or "")

            def _obs_ledger_from_worker_sync(sync: dict[str, Any]) -> None:
                fields = {
                    "symbol": self.symbol,
                    "live_setup_id": self.live_setup_id,
                    "trade_generation": sync.get("trade_generation") or prior.get("trade_generation"),
                    "correlation_id": correlation_id,
                    "reason": sync.get("reason"),
                }
                if sync.get("blocked") and str(sync.get("reason") or "") == "retire_not_safe":
                    obs_ledger_retirement("block", **fields)
                elif sync.get("retired"):
                    obs_ledger_retirement("accept", retired=True, **fields)
                elif sync.get("ok") and sync.get("skipped"):
                    obs_ledger_retirement("accept", skipped=True, **fields)

            preflight_anchor = capture_clean_start_disk_observation_anchor(
                prior,
                preflight_long_qty=snap.long_qty,
                preflight_short_qty=snap.short_qty,
            )
            obs_preflight_anchor_captured(
                symbol=self.symbol,
                live_setup_id=self.live_setup_id,
                trade_generation=preflight_anchor.get("trade_generation"),
                state_revision=preflight_anchor.get("state_revision"),
                recovery_id=preflight_anchor.get("recovery_id"),
                correlation_id=correlation_id,
                primary_side=(prior.get("primary_side") or self.preview.get("primary_side")),
            )

            worker_sync_required = not adopt and self.executor is not None
            skip_clean_start_apply = False

            def _apply_exit_and_preview() -> bool:
                from .hlm_exit_phase_v1 import reset_exit_state_for_automatic_clean_start

                reset_fields = {
                    "symbol": self.symbol,
                    "live_setup_id": self.live_setup_id,
                    "hedge_setup_id": self.base_setup_id,
                    "correlation_id": correlation_id,
                    "trade_generation": self.preview.get("trade_generation"),
                    "primary_side": (prior.get("primary_side") or self.preview.get("primary_side")),
                }
                obs_exit_reset_started(**reset_fields)
                try:
                    reset_exit_state_for_automatic_clean_start(
                        hedge_setup_id=self.base_setup_id,
                        symbol=self.symbol,
                        strategy=dict(self.preview.get("strategy") or {}),
                    )
                except Exception as exc:
                    reason = type(exc).__name__
                    obs_exit_reset_finished(
                        "block",
                        reason=reason,
                        detail=str(exc),
                        **reset_fields,
                    )
                    obs_preview_exit_init(
                        "block",
                        reason="exit_state_reset_failed",
                        symbol=self.symbol,
                        live_setup_id=self.live_setup_id,
                        correlation_id=correlation_id,
                    )
                    return False
                obs_exit_reset_finished("accept", **reset_fields)
                try:
                    save_preview(self.preview, root=self.preview_root)
                except Exception as exc:
                    obs_preview_exit_init(
                        "block",
                        reason="preview_save_failed",
                        detail=str(exc),
                        symbol=self.symbol,
                        live_setup_id=self.live_setup_id,
                        correlation_id=correlation_id,
                    )
                    return False
                obs_preview_exit_init(
                    "accept",
                    symbol=self.symbol,
                    live_setup_id=self.live_setup_id,
                    correlation_id=correlation_id,
                )
                return True

            def _block_exit_preview_init(*, stage: str, reason: str) -> dict[str, Any]:
                obs_entry_dispatch(
                    "block",
                    symbol=self.symbol,
                    live_setup_id=self.live_setup_id,
                    reason=reason,
                    correlation_id=correlation_id,
                )
                marker_row = parse_worker_sync_marker(
                    load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or {},
                    symbol=self.symbol,
                    live_setup_id=self.live_setup_id,
                )
                if marker_row and not marker_row.get("malformed"):
                    transition_worker_sync_marker_to_failed(
                        symbol=self.symbol,
                        live_setup_id=self.live_setup_id,
                        reason=reason,
                        root=self.exec_root,
                    )
                return {
                    "ok": False,
                    "blocked": True,
                    "stage": stage,
                    "reason": reason,
                    "clean_start_worker_sync_unresolved": bool(marker_row and not marker_row.get("malformed")),
                    "actual_exchange_writes": 0,
                    "exchange_snapshot": snap.to_dict(),
                }

            def _clear_marker_if_verified(marker_row: dict[str, Any]) -> dict[str, Any]:
                disk = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or {}
                verify = verify_worker_generation_after_sync(
                    symbol=self.symbol,
                    base_setup_id=self.base_setup_id,
                    expected_trade_generation=int(disk.get("trade_generation") or 0),
                )
                if not verify.get("ok"):
                    transition_worker_sync_marker_to_failed(
                        symbol=self.symbol,
                        live_setup_id=self.live_setup_id,
                        reason=str(verify.get("reason") or "worker_verify_failed"),
                        root=self.exec_root,
                    )
                    obs_worker_sync_finished(
                        "block",
                        symbol=self.symbol,
                        live_setup_id=self.live_setup_id,
                        reason=verify.get("reason"),
                        correlation_id=correlation_id,
                    )
                    return disk
                cleared = clear_clean_start_worker_sync_unresolved(
                    symbol=self.symbol,
                    live_setup_id=self.live_setup_id,
                    recovery_id=str(marker_row.get("recovery_id") or ""),
                    state_revision=int(disk.get("state_revision") or 0),
                    trade_generation=int(disk.get("trade_generation") or 0),
                    root=self.exec_root,
                )
                obs_recovery_marker_cleared(
                    symbol=self.symbol,
                    live_setup_id=self.live_setup_id,
                    trade_generation=cleared.get("trade_generation"),
                    state_revision=cleared.get("state_revision"),
                    recovery_id=marker_row.get("recovery_id"),
                    correlation_id=correlation_id,
                )
                return cleared

            if worker_sync_required and worker_sync_marker_blocks_dependent(
                prior, symbol=self.symbol, live_setup_id=self.live_setup_id
            ):
                marker = parse_worker_sync_marker(prior, symbol=self.symbol, live_setup_id=self.live_setup_id)
                if marker is None or marker.get("malformed"):
                    obs_entry_dispatch(
                        "block",
                        symbol=self.symbol,
                        live_setup_id=self.live_setup_id,
                        reason="worker_sync_marker_malformed",
                        correlation_id=correlation_id,
                    )
                    return {
                        "ok": False,
                        "blocked": True,
                        "reason": "worker_sync_marker_malformed",
                        "actual_exchange_writes": 0,
                        "exchange_snapshot": snap.to_dict(),
                    }
                baseline = dict(marker.get("execution_baseline") or {})
                obs_recovery_resumed(
                    symbol=self.symbol,
                    live_setup_id=self.live_setup_id,
                    recovery_id=marker.get("recovery_id"),
                    trade_generation=marker.get("trade_generation"),
                    correlation_id=correlation_id,
                )
                drift = validate_disk_against_execution_baseline(prior, baseline)
                if not drift:
                    from .hlm_direction_config_v1 import worker_primary_direction_fill_gate
                    from .hlm_setup_actions_v1 import MAIN_LONG_OPEN, MAIN_SHORT_OPEN

                    direction_gate = worker_primary_direction_fill_gate(
                        action=MAIN_SHORT_OPEN if primary_side == "short" else MAIN_LONG_OPEN,
                        session_doc=prior,
                        preview_doc=self.preview,
                    )
                    if not direction_gate["allowed"]:
                        drift = direction_gate["reason"]
                obs_baseline_revalidation(
                    "block" if drift else "allow",
                    symbol=self.symbol,
                    live_setup_id=self.live_setup_id,
                    reason=drift,
                    correlation_id=correlation_id,
                )
                if drift:
                    transition_worker_sync_marker_to_failed(
                        symbol=self.symbol,
                        live_setup_id=self.live_setup_id,
                        reason=drift,
                        root=self.exec_root,
                    )
                    return {
                        "ok": False,
                        "blocked": True,
                        "stage": "clean_start_worker_sync",
                        "reason": drift,
                        "clean_start_worker_sync_unresolved": True,
                        "actual_exchange_writes": 0,
                        "exchange_snapshot": snap.to_dict(),
                    }
                from .hlm_worker_engine_v1 import synchronize_worker_trade_generation_for_new_entry

                obs_worker_sync_started(
                    symbol=self.symbol,
                    live_setup_id=self.live_setup_id,
                    trade_generation=prior.get("trade_generation"),
                    correlation_id=correlation_id,
                )
                retry_sync = synchronize_worker_trade_generation_for_new_entry(
                    prior,
                    symbol=self.symbol,
                    live_setup_id=self.live_setup_id,
                    executor=self.executor,
                    authoritative_session_generation=int(prior.get("trade_generation") or 0),
                )
                if retry_sync.get("blocked") or not retry_sync.get("ok", True):
                    reason = str(retry_sync.get("reason") or "clean_start_worker_sync_unresolved")
                    _obs_ledger_from_worker_sync(retry_sync)
                    transition_worker_sync_marker_to_failed(
                        symbol=self.symbol,
                        live_setup_id=self.live_setup_id,
                        reason=reason,
                        root=self.exec_root,
                    )
                    obs_worker_sync_finished("block", symbol=self.symbol, live_setup_id=self.live_setup_id, reason=reason)
                    return {
                        "ok": False,
                        "blocked": True,
                        "stage": "clean_start_worker_sync",
                        "reason": reason,
                        "clean_start_worker_sync_unresolved": True,
                        "actual_exchange_writes": 0,
                        "exchange_snapshot": snap.to_dict(),
                    }
                _obs_ledger_from_worker_sync(retry_sync)
                obs_worker_sync_finished("accept", symbol=self.symbol, live_setup_id=self.live_setup_id)
                if retry_sync.get("trade_generation"):
                    tg = int(retry_sync["trade_generation"])
                    prior["trade_generation"] = tg
                    self.preview["trade_generation"] = tg
                if not _apply_exit_and_preview():
                    return _block_exit_preview_init(
                        stage="clean_start_exit_preview_init",
                        reason="exit_preview_init_failed",
                    )
                prior = _clear_marker_if_verified(marker)
                if worker_sync_marker_blocks_dependent(prior, symbol=self.symbol, live_setup_id=self.live_setup_id):
                    return {
                        "ok": False,
                        "blocked": True,
                        "stage": "clean_start_worker_sync",
                        "reason": "worker_sync_verify_failed",
                        "clean_start_worker_sync_unresolved": True,
                        "actual_exchange_writes": 0,
                        "exchange_snapshot": snap.to_dict(),
                    }
                self._order_map = dict(prior.get("order_map") or {})
                skip_clean_start_apply = True

            if skip_clean_start_apply:
                clean = {"ok": True, "applied": False, "skipped": "worker_sync_recovery_only"}
            else:
                clean = prepare_automatic_clean_start_for_real_trade(
                    prior,
                    self.preview,
                    symbol=self.symbol,
                    live_setup_id=self.live_setup_id,
                    long_qty=snap.long_qty,
                    short_qty=snap.short_qty,
                    open_orders=open_rows,
                    adopt_existing_long=adopt,
                    chart_session=(body or {}).get("chart_session"),
                    executor=self.executor,
                )
            if clean.get("blocked") or not clean.get("ok", True):
                payload = start_block_audit_payload(clean)
                self._audit("start_blocked", **payload, clean_start=True)
                return {**clean, "exchange_snapshot": snap.to_dict(), "actual_exchange_writes": 0}
            if clean.get("applied") and clean.get("session"):
                cleaned = dict(clean["session"])
                loaded_preview = load_preview(self.symbol, self.live_setup_id, root=self.preview_root)
                preview_before_clean = copy.deepcopy(loaded_preview) if loaded_preview is not None else None

                try:
                    prior = persist_automatic_clean_start_session(
                        cleaned,
                        symbol=self.symbol,
                        live_setup_id=self.live_setup_id,
                        cleared_fields=list(clean.get("cleared_fields") or []),
                        root=self.exec_root,
                        preflight_anchor=preflight_anchor,
                        worker_sync_pending_commit=worker_sync_required,
                    )
                    prior = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or prior
                except RealSessionPersistError as exc:
                    reason = str(exc).replace(" ", "_") or "clean_start_persist_blocked"
                    reloaded = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or {}
                    self._order_map = dict(reloaded.get("order_map") or {})
                    if preview_before_clean is not None:
                        self.preview = preview_before_clean
                    self._audit(
                        "start_blocked",
                        reason=reason,
                        detail=str(exc),
                        clean_start=True,
                        actual_exchange_writes=0,
                    )
                    return {
                        "ok": False,
                        "blocked": True,
                        "reason": reason,
                        "actual_exchange_writes": 0,
                        "exchange_snapshot": snap.to_dict(),
                    }
                except HlmSessionRevisionStaleError as exc:
                    reloaded = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or {}
                    self._order_map = dict(reloaded.get("order_map") or {})
                    if preview_before_clean is not None:
                        self.preview = preview_before_clean
                    self._audit(
                        "start_blocked",
                        reason="session_revision_stale",
                        detail=str(exc),
                        clean_start=True,
                        actual_exchange_writes=0,
                    )
                    return {
                        "ok": False,
                        "blocked": True,
                        "reason": "session_revision_stale",
                        "actual_exchange_writes": 0,
                        "exchange_snapshot": snap.to_dict(),
                    }
                self._order_map = dict(prior.get("order_map") or {})
                if worker_sync_required:
                    from .hlm_worker_engine_v1 import synchronize_worker_trade_generation_for_new_entry

                    marker = parse_worker_sync_marker(prior, symbol=self.symbol, live_setup_id=self.live_setup_id)
                    obs_worker_sync_started(
                        symbol=self.symbol,
                        live_setup_id=self.live_setup_id,
                        trade_generation=prior.get("trade_generation"),
                        correlation_id=correlation_id,
                    )
                    worker_sync = synchronize_worker_trade_generation_for_new_entry(
                        prior,
                        symbol=self.symbol,
                        live_setup_id=self.live_setup_id,
                        executor=self.executor,
                    )
                    if worker_sync.get("blocked") or not worker_sync.get("ok", True):
                        reason = str(worker_sync.get("reason") or "worker_generation_sync_failed")
                        _obs_ledger_from_worker_sync(worker_sync)
                        transition_worker_sync_marker_to_failed(
                            symbol=self.symbol,
                            live_setup_id=self.live_setup_id,
                            reason=reason,
                            root=self.exec_root,
                        )
                        prior = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or prior
                        self._order_map = dict(prior.get("order_map") or {})
                        obs_worker_sync_finished(
                            "block",
                            symbol=self.symbol,
                            live_setup_id=self.live_setup_id,
                            reason=reason,
                            correlation_id=correlation_id,
                        )
                        self._audit(
                            "start_blocked",
                            reason=reason,
                            stage="clean_start_worker_sync",
                            clean_start=True,
                            actual_exchange_writes=0,
                        )
                        return {
                            "ok": False,
                            "blocked": True,
                            "stage": "clean_start_worker_sync",
                            "reason": reason,
                            "clean_start_worker_sync_unresolved": True,
                            "trade_generation": prior.get("trade_generation"),
                            "actual_exchange_writes": 0,
                            "exchange_snapshot": snap.to_dict(),
                        }
                    _obs_ledger_from_worker_sync(worker_sync)
                    obs_worker_sync_finished("accept", symbol=self.symbol, live_setup_id=self.live_setup_id)
                    if worker_sync.get("trade_generation"):
                        tg = int(worker_sync["trade_generation"])
                        prior["trade_generation"] = tg
                        cleaned["trade_generation"] = tg
                        self.preview["trade_generation"] = tg
                    if not _apply_exit_and_preview():
                        return _block_exit_preview_init(
                            stage="clean_start_exit_preview_init",
                            reason="exit_preview_init_failed",
                        )
                    if marker and not marker.get("malformed"):
                        prior = _clear_marker_if_verified(marker)
                    self._order_map = dict(prior.get("order_map") or {})
                    if worker_sync_marker_blocks_dependent(prior, symbol=self.symbol, live_setup_id=self.live_setup_id):
                        return {
                            "ok": False,
                            "blocked": True,
                            "stage": "clean_start_worker_sync",
                            "reason": "worker_sync_verify_failed",
                            "clean_start_worker_sync_unresolved": True,
                            "actual_exchange_writes": 0,
                            "exchange_snapshot": snap.to_dict(),
                        }
                elif clean.get("applied"):
                    if not _apply_exit_and_preview():
                        return _block_exit_preview_init(
                            stage="clean_start_exit_preview_init",
                            reason="exit_preview_init_failed",
                        )
                self._audit(
                    "real_clean_start_applied",
                    archive_path=clean.get("archive_path"),
                    trade_generation=clean.get("trade_generation"),
                    cleared_fields=clean.get("cleared_fields"),
                    actual_exchange_writes=0,
                )
            if worker_sync_required or clean.get("applied") or skip_clean_start_apply:
                disk_gate = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or {}
                if not worker_sync_marker_blocks_dependent(
                    disk_gate, symbol=self.symbol, live_setup_id=self.live_setup_id
                ):
                    obs_entry_dispatch(
                        "permit",
                        symbol=self.symbol,
                        live_setup_id=self.live_setup_id,
                        trade_generation=disk_gate.get("trade_generation"),
                        correlation_id=correlation_id,
                        primary_side=disk_gate.get("primary_side"),
                    )
            guard = write_guard_symbol(symbol=self.symbol, setup_id=self.base_setup_id, live_armed=True)
            self._audit("real_start_begin", guard=guard, drawing_id=body.get("drawing_id"))
            prepare_primary_open = (
                prepare_main_short_open
                if primary_side == "short"
                else prepare_main_long_open
            )
            if adopt:
                if primary_qty <= 0:
                    return {"ok": False, "blocked": True, "reason": f"adopt_no_{primary_side}_on_exchange", "actual_exchange_writes": 0}
                self.preview.setdefault("strategy", {})["planned_long_qty"] = format(primary_qty, "f")
                (self.preview.setdefault("readiness", {}))["variant"] = "B"
            prep_body = self._rebuild_body(
                {
                    **body,
                    "adopt_existing_long_confirmed": adopt,
                    "readiness_variant": "B" if primary_qty > 0 or adopt else "A",
                }
            )
            rebuild_order_preparation(self.preview, body=prep_body)
            writes = 0
            placed: list[dict[str, Any]] = []
            strat = self.preview.get("strategy") or {}
            q0 = Decimal(str(strat.get("planned_long_qty") or "0"))
            entry_type = str(strat.get("entry_type") or "Market").strip()
            if entry_type == "Limit" and not adopt:
                lim_raw = strat.get("limit_price")
                if lim_raw in (None, ""):
                    return {
                        "ok": False,
                        "blocked": True,
                        "reason": "limit_price_required",
                        "actual_exchange_writes": 0,
                    }
                try:
                    if Decimal(str(lim_raw)) <= 0:
                        raise ValueError("non-positive")
                except Exception:
                    return {
                        "ok": False,
                        "blocked": True,
                        "reason": "invalid_limit_price",
                        "actual_exchange_writes": 0,
                    }
            entry_submit_status = None
            entry_skip = adopt or primary_qty > 0 or q0 <= 0
            entry_exchange_error = None
            entry_rest_confirm: dict[str, Any] | None = None
            exec_doc = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or {}
            from .hlm_live_entry_terminal_reconcile_v1 import resolve_entry_order_link_generation

            link_gen = resolve_entry_order_link_generation(exec_doc)
            if not adopt and primary_qty <= 0 and q0 > 0:
                from .hlm_private_ws_service_v1 import private_ws_entry_gate

                ws_gate = private_ws_entry_gate()
                if not ws_gate.get("ok"):
                    self._audit(
                        "start_blocked",
                        reason=ws_gate.get("reason") or "private_ws_not_ready",
                        private_ws_readiness=(ws_gate.get("private_ws_readiness") or {}),
                        actual_exchange_writes=0,
                    )
                    return {
                        "ok": False,
                        "blocked": True,
                        "reason": ws_gate.get("reason") or "private_ws_not_ready",
                        "actual_exchange_writes": 0,
                        "private_ws_readiness": ws_gate.get("private_ws_readiness"),
                    }
                from .hlm_worker_engine_v1 import reconcile_stale_worker_accounting_before_new_entry

                acct_recon = reconcile_stale_worker_accounting_before_new_entry(
                    exec_doc,
                    symbol=self.symbol,
                    live_setup_id=self.live_setup_id,
                    long_qty=snap.long_qty,
                    short_qty=snap.short_qty,
                    open_orders=open_rows,
                    executor=self.executor,
                )
                if acct_recon.get("blocked"):
                    self._audit(
                        "new_entry_worker_accounting_blocked",
                        reconciliation=acct_recon,
                        actual_exchange_writes=0,
                    )
                    return {
                        "ok": False,
                        "blocked": True,
                        "reason": acct_recon.get("reason") or "worker_accounting_reconcile_blocked",
                        "actual_exchange_writes": 0,
                        "worker_accounting_reconcile": acct_recon,
                    }
                if acct_recon.get("retired"):
                    self._audit(
                        "new_entry_worker_accounting_retired",
                        reconciliation=acct_recon,
                        actual_exchange_writes=0,
                    )
                recon_tg = acct_recon.get("trade_generation")
                if recon_tg is not None and int(exec_doc.get("trade_generation") or 0) != int(recon_tg):
                    try:
                        exec_doc = persist_real_session_patch(
                            self.symbol,
                            self.live_setup_id,
                            {"trade_generation": int(recon_tg)},
                            root=self.exec_root,
                        )
                    except HlmSessionRevisionStaleError:
                        return {
                            "ok": False,
                            "blocked": True,
                            "reason": "session_revision_stale",
                            "actual_exchange_writes": 0,
                            "worker_accounting_reconcile": acct_recon,
                        }
                    if int(self.preview.get("trade_generation") or 0) < int(recon_tg):
                        self.preview["trade_generation"] = int(recon_tg)
                        save_preview(self.preview, root=self.preview_root)
                elif acct_recon.get("reason") == "session_trade_generation_persist_failed":
                    return {
                        "ok": False,
                        "blocked": True,
                        "reason": acct_recon.get("reason"),
                        "actual_exchange_writes": 0,
                        "worker_accounting_reconcile": acct_recon,
                    }
                lim = strat.get("limit_price")
                prep = prepare_primary_open(
                    symbol=self.symbol,
                    live_setup_id=self.live_setup_id,
                    live_line_ref="live-entry",
                    revision=int(self.preview.get("revision") or 0),
                    entry_type=str(strat.get("entry_type") or "Market"),
                    qty=q0,
                    limit_price=Decimal(str(lim)) if lim is not None else None,
                    order_link_generation=link_gen,
                )
                if prep.get("ok"):
                    from .hlm_trade_coordinator_v1 import (
                        ACTION_MAIN_LONG_OPEN,
                        ACTION_MAIN_SHORT_OPEN,
                        finalize_pending_intent_from_submit_out,
                        pending_intent_action_id,
                        require_coordinator_write_authorization,
                    )

                    entry_action = (
                        ACTION_MAIN_SHORT_OPEN
                        if primary_side == "short"
                        else ACTION_MAIN_LONG_OPEN
                    )
                    entry_gate = require_coordinator_write_authorization(
                        session_doc=exec_doc,
                        symbol=self.symbol,
                        live_setup_id=self.live_setup_id,
                        action=entry_action,
                        accounting_long=snap.long_qty,
                        accounting_short=snap.short_qty,
                        open_orders=open_rows,
                        open_orders_snapshot_ok=True,
                        preview=self.preview,
                        source_path=f"real_session_main_{primary_side}_open",
                    )
                    if not entry_gate.get("authorized"):
                        try:
                            from .hlm_productive_component_obs_v1 import obs_entry_submit_classified

                            obs_entry_submit_classified(
                                symbol=self.symbol,
                                live_setup_id=self.live_setup_id,
                                entry_submit_status=None,
                                actual_exchange_writes=0,
                                trade_generation=exec_doc.get("trade_generation"),
                                source_path=f"real_session_main_{primary_side}_open",
                                blocked=True,
                                reason=entry_gate.get("reason") or "coordinator_denied_entry",
                                action_id=entry_gate.get("action_id"),
                            )
                        except Exception:
                            pass
                        return {
                            "ok": False,
                            "blocked": True,
                            "reason": entry_gate.get("reason") or "coordinator_denied_entry",
                            "actual_exchange_writes": 0,
                            "trade_coordinator_enforcement": entry_gate,
                        }
                    if st:
                        st.mark("create_dispatch")
                    ws_gate_submit = private_ws_entry_gate()
                    if not ws_gate_submit.get("ok"):
                        return {
                            "ok": False,
                            "blocked": True,
                            "reason": ws_gate_submit.get("reason") or "private_ws_not_ready",
                            "actual_exchange_writes": 0,
                            "private_ws_readiness": ws_gate_submit.get("private_ws_readiness"),
                            "execution_stage": "pre_submit_private_ws_gate",
                        }
                    out = self.executor.submit_prepared_order(prep, symbol=self.symbol, setup_id=self.base_setup_id)
                    finalize_pending_intent_from_submit_out(
                        session_doc=exec_doc,
                        symbol=self.symbol,
                        live_setup_id=self.live_setup_id,
                        action=entry_action,
                        submit_out=out if isinstance(out, dict) else None,
                        action_id=pending_intent_action_id(exec_doc, entry_action)
                        or entry_gate.get("action_id"),
                    )
                    writes += int(out.get("actual_exchange_writes") or 0)
                    confirm = out.get("confirm") or {}
                    oid = confirm.get("order_id") or out.get("order_id") or (confirm.get("orderId"))
                    entry_type = str(strat.get("entry_type") or "Market")
                    entry_submit_status = classify_entry_submit(
                        submit_out=out,
                        adopt_existing_long=False,
                        skip_entry=False,
                        entry_type=entry_type,
                    )
                    entry_exchange_error = out.get("exchange_error")
                    try:
                        from .hlm_productive_component_obs_v1 import obs_entry_submit_classified

                        obs_entry_submit_classified(
                            symbol=self.symbol,
                            live_setup_id=self.live_setup_id,
                            entry_submit_status=entry_submit_status,
                            actual_exchange_writes=writes,
                            order_id=str(oid) if oid else None,
                            order_link_id=str(prep.get("order_link_id") or "") or None,
                            trade_generation=exec_doc.get("trade_generation"),
                            source_path=f"real_session_main_{primary_side}_open",
                            action_id=entry_gate.get("action_id"),
                        )
                    except Exception:
                        pass
                    if writes > 0 and (oid or prep.get("order_link_id")):
                        entry_rest_confirm = dict(confirm) if isinstance(confirm, dict) else None
                        self._order_map[LIVE_ENTRY_REF] = {
                            "order_id": str(oid or ""),
                            "order_link_id": str(prep.get("order_link_id") or ""),
                            "trade_generation": exec_doc.get("trade_generation"),
                        }
                    elif entry_submit_status in ("DEFINITIVELY_REJECTED",) and writes <= 0:
                        prune_failed_entry_mapping(
                            self._order_map,
                            entry_submit_status=entry_submit_status,
                            writes=writes,
                        )
                    self._audit(
                        f"main_{primary_side}_open",
                        setup_id=self.base_setup_id,
                        order_link_id=prep.get("order_link_id"),
                        order_id=oid,
                        order_params=prep.get("body"),
                        exchange_confirm=confirm,
                        exchange_error=entry_exchange_error,
                        entry_submit_status=entry_submit_status,
                        actual_exchange_writes=writes,
                    )
                    placed.append(out)
                else:
                    entry_submit_status = "DEFINITIVELY_REJECTED"
                    entry_exchange_error = {"message": str(prep.get("error") or "prepare_failed")}
            elif adopt:
                if primary_side == "short":
                    try:
                        exec_doc = persist_real_session_patch(
                            self.symbol,
                            self.live_setup_id,
                            {"primary_side": primary_side},
                            root=self.exec_root,
                            expected_trade_generation=exec_doc.get("trade_generation"),
                        )
                    except (RealSessionPersistError, HlmSessionRevisionStaleError):
                        return {
                            "ok": False,
                            "blocked": True,
                            "reason": "session_direction_persist_failed",
                            "actual_exchange_writes": 0,
                        }
                self._audit(
                    f"adopt_existing_{primary_side}",
                    setup_id=self.base_setup_id,
                    positions=snap.to_dict(),
                    planned_long_qty=strat.get("planned_long_qty"),
                )
            entry_type_sess = str((self.preview.get("strategy") or {}).get("entry_type") or "Market")
            session_live = entry_allows_live_session(
                entry_submit_status, adopt=adopt, entry_type=entry_type_sess
            )
            if session_live:
                init_real_exit_state_from_preview(self.preview)
            if session_live:
                from .hlm_live_real_worker_bridge_v1 import get_engine

                get_engine(symbol=self.symbol, setup_id=self.live_setup_id)
            doc = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or {}
            doc["entry_cancelled"] = False
            doc["disabled_line_refs"] = list(doc.get("disabled_line_refs") or [])
            doc["setup_completed"] = False
            doc["deferred_disabled"] = False
            if entry_submit_status:
                doc["entry_submit_status"] = entry_submit_status
            if link_gen > 1 or exec_doc.get("entry_order_link_generation"):
                doc["entry_order_link_generation"] = link_gen
            doc["last_entry_actual_exchange_writes"] = writes
            doc.pop("entry_submit_inflight", None)
            if entry_exchange_error:
                doc["exchange_error"] = sanitize_exchange_error(entry_exchange_error)
            prune_failed_entry_mapping(
                self._order_map,
                entry_submit_status=entry_submit_status,
                writes=writes,
            )
            pending_live = limit_entry_exchange_accepted(
                entry_submit_status=entry_submit_status,
                adopt=adopt,
                entry_type=entry_type_sess,
                actual_exchange_writes=writes,
            )
            if (
                entry_submit_status == "UNKNOWN_RECONCILIATION_REQUIRED"
                and str(entry_type_sess).lower() == "limit"
                and writes > 0
            ):
                pending_live = True
                session_live = False
            doc["pending_entry_session_active"] = pending_live
            lim_ex = strat.get("limit_price")
            if pending_live and lim_ex not in (None, ""):
                doc["entry_limit_price_exchange"] = str(lim_ex)
            save_real_session(
                {
                    **doc,
                    "symbol": self.symbol,
                    "live_setup_id": self.live_setup_id,
                    "order_map": self._order_map,
                    "real_session_active": session_live,
                },
                root=self.exec_root,
            )
            entry_execution_recovery: dict[str, Any] | None = None
            if (
                session_live
                and entry_submit_status == "ORDER_CONFIRMED"
                and str(entry_type_sess).lower() == "market"
                and not adopt
            ):
                from .hlm_flat_accounting_recovery_v1 import try_recover_live_entry_executions_after_rest_confirm

                recover_sess = {
                    **doc,
                    "symbol": self.symbol,
                    "live_setup_id": self.live_setup_id,
                    "order_map": self._order_map,
                    "real_session_active": session_live,
                    "entry_submit_status": entry_submit_status,
                    "trade_generation": doc.get("trade_generation")
                    or exec_doc.get("trade_generation")
                    or self.preview.get("trade_generation"),
                    "entry_order_link_generation": link_gen,
                }
                entry_execution_recovery = try_recover_live_entry_executions_after_rest_confirm(
                    symbol=self.symbol,
                    hedge_setup_id=self.base_setup_id,
                    session=recover_sess,
                    executor=self.executor,
                    rest_confirm=entry_rest_confirm,
                )
            if st:
                st.mark("session_persistence")
            if pending_live:
                from .hlm_live_pending_entry_v1 import sync_pending_entry_order_binding

                rebound = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or doc
                bind_orders = list(open_rows or [])
                if not bind_orders:
                    try:
                        if om is None:
                            om = self.executor._om_or_load()
                        bind_orders = list(om.fetch_open_orders(self.symbol, category="linear") or [])
                    except Exception:
                        bind_orders = []
                bind_out = sync_pending_entry_order_binding(
                    rebound,
                    symbol=self.symbol,
                    live_setup_id=self.live_setup_id,
                    open_orders=bind_orders,
                    preview=self.preview,
                )
                if (
                    bind_out.get("updated")
                    and rebound.get("entry_submit_status") == "UNKNOWN_RECONCILIATION_REQUIRED"
                ):
                    rebound["entry_submit_status"] = "EXCHANGE_ACCEPTED"
                    save_real_session(rebound, root=self.exec_root)
                    entry_submit_status = "EXCHANGE_ACCEPTED"
                self._order_map = dict(rebound.get("order_map") or self._order_map)
                if st:
                    st.mark("order_binding")
            self.preview["real_session_active"] = session_live
            self.preview["pending_entry_session_active"] = pending_live
            self._persist(real_session_active=session_live)
            if pending_live:
                return {
                    "ok": True,
                    "real_session_active": False,
                    "pending_entry_session_active": True,
                    "entry_submit_status": entry_submit_status,
                    "exchange_error": sanitize_exchange_error(entry_exchange_error),
                    "adopt_existing_long": adopt,
                    "placed_orders": placed,
                    "exchange_snapshot": snap.to_dict(),
                    "actual_exchange_writes": writes,
                    "message": "limit_entry_pending_fill",
                }
            if not session_live and not entry_skip:
                return {
                    "ok": False,
                    "blocked": True,
                    "reason": "entry_submit_failed",
                    "entry_submit_status": entry_submit_status,
                    "exchange_error": sanitize_exchange_error(entry_exchange_error),
                    "real_session_active": False,
                    "adopt_existing_long": adopt,
                    "placed_orders": placed,
                    "exchange_snapshot": snap.to_dict(),
                    "actual_exchange_writes": writes,
                }
            priority_hedge_reconcile: dict[str, Any] | None = None
            from .hlm_flat_accounting_recovery_v1 import live_entry_mapping_with_rest_confirm

            confirmed_entry = live_entry_mapping_with_rest_confirm(
                {}, entry_rest_confirm
            )
            confirmed_entry_qty = Decimal(
                str(confirmed_entry.get("cum_exec_qty") or "0")
            )
            if (
                session_live
                and entry_submit_status == "ORDER_CONFIRMED"
                and str(entry_type_sess).lower() == "market"
                and not adopt
                and confirmed_entry_qty > 0
            ):
                from .hlm_autonomous_worker_config_v1 import autonomous_observe_only

                if not autonomous_observe_only():
                    from .hlm_autonomous_worker_v1 import dispatch_priority_hedge_after_confirmed_long

                    ent_oid = str((self._order_map.get(LIVE_ENTRY_REF) or {}).get("order_id") or "")
                    priority_hedge_reconcile = dispatch_priority_hedge_after_confirmed_long(
                        self.symbol,
                        self.live_setup_id,
                        confirmed_long_qty=confirmed_entry_qty,
                        primary_side=primary_side,
                        order_id=ent_oid,
                    )
            out_start = {
                "ok": True,
                "real_session_active": session_live,
                "pending_entry_session_active": False,
                "entry_submit_status": entry_submit_status,
                "exchange_error": sanitize_exchange_error(entry_exchange_error),
                "adopt_existing_long": adopt,
                "placed_orders": placed,
                "exchange_snapshot": snap.to_dict(),
                "actual_exchange_writes": writes,
            }
            if priority_hedge_reconcile is not None:
                out_start["priority_hedge_reconcile"] = priority_hedge_reconcile
            if entry_execution_recovery is not None:
                out_start["entry_execution_recovery"] = entry_execution_recovery
            return out_start

    def activate_deferred_orders(self, *, body: dict[str, Any] | None = None) -> dict[str, Any]:
        if not real_execution_armed():
            return {"ok": False, "blocked": True, "reason": "real_execution_locked", "actual_exchange_writes": 0}
        from .hlm_hedge_execution_gate_v1 import hedge_execution_writes_allowed

        if not hedge_execution_writes_allowed():
            return {
                "ok": True,
                "blocked": True,
                "reason": "hedge_execution_gate_off",
                "pending": [],
                "pending_count": 0,
                "actual_exchange_writes": 0,
            }
        from .hlm_live_entry_preparation_v1 import hedge_auto_placement_allowed

        if not hedge_auto_placement_allowed(self.preview):
            return {
                "ok": False,
                "blocked": True,
                "reason": "hedge_not_configured",
                "actual_exchange_writes": 0,
            }
        with serialized_setup(self.symbol, self.live_setup_id):
            self.reconcile_exchange_snapshot()
            doc = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or {}
            disabled = {str(x) for x in (doc.get("disabled_line_refs") or [])}
            entry_cancelled = bool(doc.get("entry_cancelled"))
            rb = self._rebuild_body(body)
            out = run_deferred_submissions(
                preview=self.preview,
                rebuild_body=rb,
                order_map=self._order_map,
                disabled_refs=disabled,
                entry_cancelled=entry_cancelled,
                submit_fn=lambda ref, b: self.submit_line_order(live_line_ref=ref, body={**(body or {}), **(b or {})}),
            )
            save_preview(self.preview, root=self.preview_root)
            self._persist()
            if out.get("placed"):
                self._audit("deferred_submit", setup_id=self.base_setup_id, placed=out.get("placed"))
            return out

    def cancel_main_entry_order(self) -> dict[str, Any]:
        if not real_execution_armed():
            return {"ok": False, "blocked": True, "reason": "real_execution_locked", "actual_exchange_writes": 0}
        mapped = self._order_map.get(LIVE_ENTRY_REF) or {}
        if not mapped:
            doc = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or {}
            doc["entry_cancelled"] = True
            doc["disabled_line_refs"] = list(set(doc.get("disabled_line_refs") or []) | {LIVE_ENTRY_REF})
            save_real_session(doc, root=self.exec_root)
            return {"ok": True, "skipped": "no_open_entry_order", "entry_cancelled": True, "actual_exchange_writes": 0}
        out = self.cancel_line_order(live_line_ref=LIVE_ENTRY_REF)
        self._audit("entry_cancel", setup_id=self.base_setup_id, cancellation=out)
        return {**out, "entry_cancel_requested": True}

    def _fetch_open_order_rows(self) -> list[dict[str, Any]]:
        try:
            om = self.executor._om_or_load()
            return list(om.fetch_open_orders(self.symbol, category="linear") or [])
        except Exception:
            return []

    def execute_main_entry_limit_amend(
        self,
        *,
        new_limit_price: str,
        user_confirmed_immediate: bool = False,
    ) -> dict[str, Any]:
        from contextlib import nullcontext

        from .hlm_entry_amend_timing_v1 import current_timing, entry_amend_timing_scope
        from .hlm_instrument_precision_v1 import round_trade_price
        from .hlm_live_entry_amend_v1 import (
            amend_result_to_session_updates,
            entry_amend_preflight,
            resolve_entry_open_order,
        )
        from .hlm_live_pending_entry_v1 import (
            pending_entry_pre_amend_reconcile,
            reconcile_pending_entry_session,
        )

        if not real_execution_armed():
            return {"ok": False, "blocked": True, "reason": "real_execution_locked", "actual_exchange_writes": 0}

        timing_outer = current_timing()
        ctx = entry_amend_timing_scope() if timing_outer is None else nullcontext()
        with ctx as timing_span:
            timing = timing_outer or timing_span
            timing.mark("backend_receive")
            from .hlm_setup_cooperative_yield_v1 import personal_amend_lock

            with personal_amend_lock(self.symbol, self.live_setup_id, kind="entry_limit") as _amend_req:
                if not _amend_req.acquired:
                    out = {
                        "ok": False,
                        "blocked": True,
                        "reason": _amend_req.blocked_reason,
                        "actual_exchange_writes": 0,
                    }
                    out["timing"] = timing.to_dict()
                    return out
                timing.mark("lock_acquired")
                doc = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or {}
                if doc.get("entry_cancelled"):
                    out = {"ok": False, "blocked": True, "reason": "entry_cancelled", "actual_exchange_writes": 0}
                    out["timing"] = timing.to_dict()
                    return out
                if doc.get("entry_amend_inflight"):
                    out = {"ok": False, "blocked": True, "reason": "entry_amend_inflight", "actual_exchange_writes": 0}
                    out["timing"] = timing.to_dict()
                    return out
                if doc.get("entry_cancel_inflight"):
                    out = {"ok": False, "blocked": True, "reason": "entry_cancel_inflight", "actual_exchange_writes": 0}
                    out["timing"] = timing.to_dict()
                    return out
                self._order_map = dict(doc.get("order_map") or self._order_map)
                open_rows = self._fetch_open_order_rows()
                timing.note_rest_read(1)
                timing.mark("pre_amend_exchange_read")
                pre_rec = pending_entry_pre_amend_reconcile(
                    symbol=self.symbol,
                    live_setup_id=self.live_setup_id,
                    doc=doc,
                    preview=self.preview,
                    preview_root=self.preview_root,
                    persist_preview=True,
                    open_orders=open_rows,
                    executor=self.executor,
                    interactive_amend=True,
                )
                if pre_rec.get("needs_lifecycle_reconcile"):
                    reason = str(pre_rec.get("reason") or "")
                    if reason in (
                        "no_open_entry_order_on_exchange",
                        "entry_order_already_filled",
                        "entry_order_terminal",
                    ):
                        timing.mark("lifecycle_reconcile_skipped_terminal_hot_path")
                        revert = (doc.get("order_map") or {}).get(LIVE_ENTRY_REF) or {}
                        confirmed = revert.get("confirmed_limit_price") or doc.get(
                            "entry_limit_price_exchange"
                        )
                        out = {
                            "ok": False,
                            "blocked": True,
                            "reason": reason,
                            "revert_price": confirmed,
                            "chart_rollback": True,
                            "needs_state_refresh": True,
                            "fast_fill_amend_abort": True,
                            "actual_exchange_writes": 0,
                        }
                        out["timing"] = timing.to_dict()
                        return out
                    from .hlm_live_entry_terminal_reconcile_v1 import reconcile_entry_lifecycle_session

                    timing.mark("lifecycle_reconcile_begin")
                    reconcile_entry_lifecycle_session(
                        symbol=self.symbol,
                        live_setup_id=self.live_setup_id,
                        session=doc,
                        executor=self.executor,
                        preview=self.preview,
                        preview_root=self.preview_root,
                        persist_preview=True,
                        operator="hlm_entry_amend_hot_path",
                    )
                    timing.mark("lifecycle_reconcile_end")
                    doc = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or doc
                elif pre_rec.get("needs_full_reconcile"):
                    reconcile_pending_entry_session(
                        symbol=self.symbol,
                        live_setup_id=self.live_setup_id,
                        doc=doc,
                        executor=self.executor,
                        preview=self.preview,
                        preview_root=self.preview_root,
                        persist_preview=True,
                        open_orders=open_rows,
                        interactive_amend=False,
                    )
                if pre_rec.get("blocked") and not pre_rec.get("ok"):
                    revert = (doc.get("order_map") or {}).get(LIVE_ENTRY_REF) or {}
                    confirmed = revert.get("confirmed_limit_price") or doc.get("entry_limit_price_exchange")
                    out = {
                        "ok": False,
                        "blocked": True,
                        "reason": pre_rec.get("reason") or "entry_reconciliation_required",
                        "revert_price": confirmed,
                        "chart_rollback": True,
                        "needs_state_refresh": True,
                        "actual_exchange_writes": 0,
                    }
                    out["timing"] = timing.to_dict()
                    return out
                if doc.get("entry_submit_status") == "ORDER_CONFIRMED":
                    revert = (doc.get("order_map") or {}).get(LIVE_ENTRY_REF) or {}
                    confirmed = revert.get("confirmed_limit_price") or doc.get(
                        "entry_limit_price_exchange"
                    )
                    out = {
                        "ok": False,
                        "blocked": True,
                        "reason": "entry_order_already_filled",
                        "revert_price": confirmed,
                        "chart_rollback": True,
                        "needs_state_refresh": True,
                        "fast_fill_amend_abort": True,
                        "actual_exchange_writes": 0,
                    }
                    out["timing"] = timing.to_dict()
                    return out
                timing.mark("preflight_begin")
                from .hlm_limit_amend_quotes_v1 import fetch_limit_amend_quote_snapshot

                om = self.executor._om_or_load()
                quotes = fetch_limit_amend_quote_snapshot(self.symbol, order_manager=om)
                pre = entry_amend_preflight(
                    symbol=self.symbol,
                    setup_id=self.live_setup_id,
                    session=doc,
                    open_orders=open_rows,
                    new_price_raw=Decimal(str(new_limit_price)),
                    order_manager=om,
                    quote_snapshot=quotes,
                )
                timing.mark("preflight_end")
                if pre.get("confirm_required") and not user_confirmed_immediate:
                    out = {
                        "ok": False,
                        "blocked": True,
                        "reason": "limit_would_execute_immediately",
                        "confirm_required": True,
                        "preflight": pre,
                        "revert_price": pre.get("revert_price"),
                        "chart_rollback": True,
                        "actual_exchange_writes": 0,
                    }
                    out["timing"] = timing.to_dict()
                    return out
                if not pre.get("ok"):
                    revert = (doc.get("order_map") or {}).get(LIVE_ENTRY_REF) or {}
                    confirmed = revert.get("confirmed_limit_price") or doc.get("entry_limit_price_exchange")
                    out = {
                        "ok": False,
                        "blocked": bool(pre.get("blocked")),
                        "reason": pre.get("reason"),
                        "preflight": pre,
                        "revert_price": confirmed,
                        "actual_exchange_writes": 0,
                    }
                    out["timing"] = timing.to_dict()
                    return out
                rounded = str(pre["rounded_price"])
                open_row = resolve_entry_open_order(
                    symbol=self.symbol,
                    setup_id=self.live_setup_id,
                    session=doc,
                    open_orders=open_rows,
                )
                cur_px = str((open_row or {}).get("price") or "")
                if cur_px and round_trade_price(self.symbol, Decimal(cur_px)) == Decimal(rounded):
                    strat = dict(self.preview.get("strategy") or {})
                    strat["limit_price"] = rounded
                    self.preview["strategy"] = strat
                    self._persist()
                    out = {"ok": True, "skipped": "price_unchanged", "actual_exchange_writes": 0}
                    out["timing"] = timing.to_dict()
                    return out

                persist_real_session_patch(
                    self.symbol,
                    self.live_setup_id,
                    {"entry_amend_inflight": True},
                    root=self.exec_root,
                )
                self._audit(
                    "entry_limit_amend_begin",
                    order_id=pre.get("order_id"),
                    new_price=rounded,
                    setup_id=self.base_setup_id,
                )
                from .hlm_trade_coordinator_v1 import (
                    ACTION_ENTRY_LIMIT_AMEND,
                    finalize_pending_intent_from_submit_out,
                    pending_intent_action_id,
                    require_coordinator_write_authorization,
                )

                amend_gate = require_coordinator_write_authorization(
                    session_doc=doc,
                    symbol=self.symbol,
                    live_setup_id=self.live_setup_id,
                    action=ACTION_ENTRY_LIMIT_AMEND,
                    open_orders=open_rows,
                    open_orders_snapshot_ok=True,
                    preview=self.preview,
                    source_path="real_session_entry_limit_amend",
                )
                if not amend_gate.get("authorized"):
                    persist_real_session_patch(
                        self.symbol,
                        self.live_setup_id,
                        {"entry_amend_inflight": False},
                        root=self.exec_root,
                    )
                    out = {
                        "ok": False,
                        "blocked": True,
                        "reason": amend_gate.get("reason") or "coordinator_denied_entry_amend",
                        "actual_exchange_writes": 0,
                        "trade_coordinator_enforcement": amend_gate,
                    }
                    out["timing"] = timing.to_dict()
                    return out
                timing.mark("amend_dispatch")
                amend_out = self.executor.submit_entry_limit_amend(
                    symbol=self.symbol,
                    order_id=str(pre["order_id"]),
                    price=rounded,
                    order_link_id=str(pre.get("order_link_id") or "") or None,
                    expected_qty=str(pre.get("leaves_qty") or "") or None,
                    open_orders=None,
                )
                writes = int(amend_out.get("actual_exchange_writes") or 0)
                finalize_pending_intent_from_submit_out(
                    session_doc=doc,
                    symbol=self.symbol,
                    live_setup_id=self.live_setup_id,
                    action=ACTION_ENTRY_LIMIT_AMEND,
                    submit_out=amend_out if isinstance(amend_out, dict) else None,
                    action_id=pending_intent_action_id(doc, ACTION_ENTRY_LIMIT_AMEND)
                    or amend_gate.get("action_id"),
                )
                doc = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or doc
                if amend_out.get("ok") and writes > 0:
                    amend_result_to_session_updates(
                        session=doc,
                        preflight=pre,
                        amend_out=amend_out,
                        rounded_price=rounded,
                    )
                    timing.mark("preview_patch_begin")
                    patch_preview_limit_price_after_amend(self.preview, limit_price=rounded)
                    timing.mark("preview_patch_end")
                    self._order_map = dict(doc.get("order_map") or self._order_map)
                    row = dict(self._order_map.get(LIVE_ENTRY_REF) or {})
                    row["confirmed_limit_price"] = rounded
                    self._order_map[LIVE_ENTRY_REF] = row
                    self._audit(
                        "entry_limit_amend_ok",
                        order_id=pre.get("order_id"),
                        price=rounded,
                        request_body=amend_out.get("request_body"),
                        actual_exchange_writes=writes,
                    )
                    timing.mark("session_persist_begin")
                    save_real_session(doc, root=self.exec_root)
                    timing.mark("session_persist_end")
                    timing.mark("preview_persist_begin")
                    self._persist()
                    timing.mark("preview_persist_end")
                    timing.mark("backend_response")
                    out = {
                        "ok": True,
                        "amend": amend_out,
                        "order_id": pre.get("order_id"),
                        "price": rounded,
                        "actual_exchange_writes": writes,
                        "timing": timing.to_dict(),
                        "overlay_price": rounded,
                    }
                    return out

                doc["entry_amend_inflight"] = False
                status = amend_out.get("status") or (
                    "UNKNOWN_RECONCILIATION_REQUIRED"
                    if writes <= 0 and amend_out.get("exchange_success") is not True
                    else None
                )
                if status:
                    doc["entry_amend_status"] = status
                revert = (doc.get("order_map") or {}).get(LIVE_ENTRY_REF) or {}
                confirmed = revert.get("confirmed_limit_price") or doc.get("entry_limit_price_exchange")
                self._audit(
                    "entry_limit_amend_fail",
                    order_id=pre.get("order_id"),
                    price=rounded,
                    result=amend_out,
                    actual_exchange_writes=writes,
                )
                save_real_session(doc, root=self.exec_root)
                timing.mark("backend_response")
                out = {
                    "ok": False,
                    "reason": amend_out.get("exchange_error") or amend_out.get("status") or "amend_rejected",
                    "amend": amend_out,
                    "revert_price": confirmed,
                    "actual_exchange_writes": writes,
                    "timing": timing.to_dict(),
                }
                return out

    def execute_main_entry_price_update(
        self,
        *,
        new_limit_price: str,
        user_confirmed_immediate: bool = False,
    ) -> dict[str, Any]:
        if not real_execution_armed():
            return {"ok": False, "blocked": True, "reason": "real_execution_locked", "actual_exchange_writes": 0}
        doc = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or {}
        if doc.get("entry_cancelled"):
            return {"ok": False, "blocked": True, "reason": "entry_cancelled", "actual_exchange_writes": 0}
        strat = dict(self.preview.get("strategy") or {})
        if str(strat.get("entry_type") or "Market") != "Limit":
            return {"ok": False, "error": "entry_not_limit", "actual_exchange_writes": 0}
        px = Decimal(str(new_limit_price))
        if px <= 0:
            raise HlmHedgeValidationError("invalid limit price")
        self._order_map = dict(doc.get("order_map") or self._order_map)
        mapped = self._order_map.get(LIVE_ENTRY_REF) or {}
        open_rows = self._fetch_open_order_rows()
        from .hlm_live_entry_amend_v1 import resolve_entry_open_order

        open_row = resolve_entry_open_order(
            symbol=self.symbol,
            setup_id=self.live_setup_id,
            session={**doc, "order_map": self._order_map},
            open_orders=open_rows,
        )
        if open_row or (
            (mapped.get("order_id") or mapped.get("order_link_id"))
            and pending_entry_session_active(doc)
        ):
            return self.execute_main_entry_limit_amend(
                new_limit_price=new_limit_price,
                user_confirmed_immediate=user_confirmed_immediate,
            )
        if mapped.get("order_id") or mapped.get("order_link_id"):
            return {
                "ok": False,
                "blocked": True,
                "reason": "entry_reconciliation_required",
                "actual_exchange_writes": 0,
            }
        strat["limit_price"] = format(px, "f")
        self.preview["strategy"] = strat
        self.preview["revision"] = int(self.preview.get("revision") or 0) + 1
        rebuild_order_preparation(self.preview, body=self._rebuild_body({}))
        save_preview(self.preview, root=self.preview_root)
        return {"ok": True, "preview_only": True, "actual_exchange_writes": 0}

    def submit_line_order(
        self,
        *,
        live_line_ref: str,
        body: dict[str, Any] | None = None,
        _strategy_automatic_tick: bool = False,
    ) -> dict[str, Any]:
        if not real_execution_armed():
            return {"ok": False, "blocked": True, "reason": "real_execution_locked", "actual_exchange_writes": 0}
        from .hlm_hedge_execution_timing_v1 import HedgeExecutionTiming

        body_in = dict(body or {})
        body_in.pop("strategy_automatic_tick", None)
        line_timing = body_in.pop("_hedge_exec_timing", None)
        if not isinstance(line_timing, HedgeExecutionTiming):
            line_timing = HedgeExecutionTiming()
        line_timing.mark("line_submit_begin")

        def _tmark(name: str) -> None:
            line_timing.mark(name)

        with serialized_setup(self.symbol, self.live_setup_id):
            _tmark("setup_lock_acquired")
            priority_dispatch = bool(body_in.get("priority_hedge_dispatch"))
            _tmark("freshness_check_begin")
            _tmark("position_read_begin")
            doc = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or {}
            confirmed_reuse_anchor = None
            snap_from_confirmed = False
            if _priority_hedge_confirmed_snapshot_reuse_eligible(
                session_doc=doc,
                body=body_in,
                symbol=self.symbol,
                live_setup_id=self.live_setup_id,
            ):
                from .hlm_central_post_fill_reconcile_v1 import confirmed_snapshot as _load_confirmed_snapshot

                confirmed_reuse_anchor = _confirmed_snapshot_fingerprint(_load_confirmed_snapshot(doc))
                snap_body = _exchange_snapshot_body_from_confirmed_submit(session_doc=doc, body=body_in)
                self.preview["exchange_snapshot_ref"] = snap_body
                snap = exchange_snapshot_for_preview(
                    self.preview,
                    {"exchange_snapshot": snap_body, "readiness_variant": snap_body.get("variant") or "B"},
                )
                snap_from_confirmed = True
                _tmark("position_read_skipped")
            else:
                snap = self.reconcile_exchange_snapshot()
                doc = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or doc
            _tmark("position_read_end")
            _tmark("freshness_check_end")
            _tmark("payload_build_begin")
            rebuild_body = {
                **self._rebuild_body(body_in),
                "_session_doc_for_order_links": doc,
            }
            rebuild_order_preparation(
                self.preview,
                body=rebuild_body,
                strategy_automatic_tick=_strategy_automatic_tick,
            )
            _tmark("payload_build_end")
            prep = next(
                (p for p in self.preview.get("prepared_orders") or [] if p.get("live_line_ref") == live_line_ref and p.get("ok")),
                None,
            )
            if not prep:
                return {"ok": False, "error": "no_prepared_order", "live_line_ref": live_line_ref, "actual_exchange_writes": 0}
            line = resolve_preview_line(self.preview, live_line_ref=live_line_ref, sim_drawing_id=None)
            if doc.get("emergency_lock"):
                return {"ok": False, "blocked": True, "reason": "emergency_lock", "actual_exchange_writes": 0}
            action = str(line.get("hedge_action") or "")
            if action in ("hedge_open_50", "re_hedge_50"):
                from .hlm_hedge_execution_gate_v1 import hedge_execution_writes_allowed

                if not hedge_execution_writes_allowed():
                    return {
                        "ok": False,
                        "blocked": True,
                        "reason": "hedge_execution_gate_off",
                        "actual_exchange_writes": 0,
                    }
                _primary_block = _hedge_open_submit_blocked_without_confirmed_primary(
                    snap=snap,
                    preview=self.preview,
                    session_doc=doc,
                )
                if _primary_block is not None:
                    return _primary_block
            if action == "hedge_close_25":
                from .hlm_trade_coordinator_v1 import ACTION_HEDGE_CLOSE_25, require_coordinator_write_authorization

                tp_gate = require_coordinator_write_authorization(
                    action=ACTION_HEDGE_CLOSE_25,
                    session_doc=doc,
                    symbol=self.symbol,
                    live_setup_id=self.live_setup_id,
                    accounting_long=snap.long_qty,
                    accounting_short=snap.short_qty,
                    open_orders=[],
                    open_orders_snapshot_ok=True,
                    preview=self.preview,
                    source_path="manual_partial_tp_line_submit",
                )
                if tp_gate.get("blocked"):
                    return {
                        **tp_gate,
                        "ok": False,
                        "actual_exchange_writes": 0,
                    }
            from .hlm_live_real_fallback_v1 import real_submit_prepared_with_fallback
            from .hlm_logical_order_link_v1 import apply_order_link_to_prepared_order

            action_link = str(line.get("hedge_action") or "")
            if action_link in ("hedge_open_50", "re_hedge_50"):
                apply_order_link_to_prepared_order(
                    prep,
                    live_setup_id=self.live_setup_id,
                    live_line_ref=live_line_ref,
                    hedge_action=action_link,
                    session_doc=doc,
                )
                save_real_session(doc, root=self.exec_root)

            if snap_from_confirmed:
                from .hlm_central_post_fill_reconcile_v1 import confirmed_snapshot as _load_confirmed_snapshot

                doc = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or doc
                if _confirmed_snapshot_fingerprint(_load_confirmed_snapshot(doc)) != confirmed_reuse_anchor:
                    snap = self.reconcile_exchange_snapshot()
                    snap_from_confirmed = False
            if not snap_from_confirmed:
                snap = exchange_snapshot_for_preview(self.preview, self._rebuild_body(body_in))
            if priority_dispatch and str(line.get("hedge_action") or "") in ("hedge_open_50", "re_hedge_50"):
                _primary_block = _hedge_open_submit_blocked_without_confirmed_primary(
                    snap=snap,
                    preview=self.preview,
                    session_doc=doc,
                )
                if _primary_block is not None:
                    return _primary_block
            leg = "short_sl" if str(line.get("hedge_action") or "").startswith("hedge_close") else "long_tp"
            _tmark("http_create_begin")
            out = real_submit_prepared_with_fallback(
                self.executor,
                prep=prep,
                symbol=self.symbol,
                setup_id=self.base_setup_id,
                live_setup_id=self.live_setup_id,
                leg=leg,
                long_qty=snap.long_qty,
                short_qty=snap.short_qty,
                session_doc=doc,
                live_line_ref=live_line_ref,
            )
            _tmark("http_create_end")
            _tmark("exchange_confirm_end")
            from .hlm_live_real_chart_order_adapter_v1 import (
                KIND_HEDGE_STOP_MARKET,
                bind_chart_line_to_exchange,
                resolve_submit_order_id,
            )

            workspace = None
            try:
                from .workspace_session import get_workspace

                workspace = get_workspace()
            except Exception:
                workspace = None
            _tmark("overlay_binding_begin")
            bind = bind_chart_line_to_exchange(
                doc,
                self.preview,
                live_line_ref=live_line_ref,
                line=line,
                prep=prep,
                submit_out=out,
                chart_kind=KIND_HEDGE_STOP_MARKET,
                workspace=workspace,
            )
            _tmark("overlay_binding_end")
            self._order_map = dict(doc.get("order_map") or self._order_map)
            oid = bind.get("order_id") or resolve_submit_order_id(out)
            _tmark("persist_begin")
            save_preview(self.preview, root=self.preview_root)
            save_real_session(doc, root=self.exec_root)
            _tmark("persist_end")
            _tmark("line_submit_end")
            self._audit(
                "line_submit",
                setup_id=self.base_setup_id,
                drawing_id=line.get("sim_drawing_id"),
                live_line_ref=live_line_ref,
                hedge_action=line.get("hedge_action"),
                order_link_id=prep.get("order_link_id"),
                order_id=oid,
                order_params=prep.get("body"),
                exchange_confirm=out.get("confirm"),
                hedge_binding=bind,
                ret_code=out.get("ret_code"),
                actual_exchange_writes=out.get("actual_exchange_writes"),
            )
            self._persist()
            line_submit_timing = line_timing.to_dict()
            return {
                **out,
                "live_line_ref": live_line_ref,
                "line": line,
                "hedge_line_timing": line_submit_timing,
            }

    def execute_hedge_line_native_trigger_amend(
        self,
        *,
        line_ref: str,
        line: dict[str, Any],
        new_trigger: str,
        existing_order_id: str | None = None,
    ) -> dict[str, Any]:
        from .hlm_live_hedge_native_trigger_amend_v1 import execute_hedge_native_trigger_amend

        return execute_hedge_native_trigger_amend(
            self,
            live_line_ref=line_ref,
            line=line,
            new_trigger=new_trigger,
            mapped_order_id=existing_order_id,
        )

    def execute_partial_tp_line_native_trigger_amend(
        self,
        *,
        line_ref: str,
        line: dict[str, Any],
        new_trigger: str,
        existing_order_id: str | None = None,
        short_qty: Decimal | None = None,
    ) -> dict[str, Any]:
        from .hlm_live_partial_tp_native_amend_v1 import execute_partial_tp_native_trigger_amend

        return execute_partial_tp_native_trigger_amend(
            self,
            live_line_ref=line_ref,
            line=line,
            new_trigger=new_trigger,
            mapped_order_id=existing_order_id,
            short_qty=short_qty,
        )

    def execute_rehedge_line_native_trigger_amend(
        self,
        *,
        line_ref: str,
        line: dict[str, Any],
        new_trigger: str,
        existing_order_id: str | None = None,
    ) -> dict[str, Any]:
        from .hlm_live_rehedge_native_amend_v1 import execute_rehedge_native_trigger_amend

        return execute_rehedge_native_trigger_amend(
            self,
            live_line_ref=line_ref,
            line=line,
            new_trigger=new_trigger,
            mapped_order_id=existing_order_id,
        )

    def execute_close_rest_line_native_trigger_amend(
        self,
        *,
        line_ref: str,
        line: dict[str, Any],
        new_trigger: str,
        existing_order_id: str | None = None,
        short_qty: Decimal | None = None,
    ) -> dict[str, Any]:
        from .hlm_live_close_rest_native_amend_v1 import execute_close_rest_native_trigger_amend

        return execute_close_rest_native_trigger_amend(
            self,
            live_line_ref=line_ref,
            line=line,
            new_trigger=new_trigger,
            mapped_order_id=existing_order_id,
            short_qty=short_qty,
        )

    def execute_hedge_line_cr(
        self,
        *,
        line_ref: str | None,
        sim_drawing_id: str | None,
        new_trigger: str,
        existing_order_id: str | None = None,
        body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not real_execution_armed():
            return {"ok": False, "blocked": True, "reason": "real_execution_locked", "actual_exchange_writes": 0}
        with serialized_setup(self.symbol, self.live_setup_id):
            from .hlm_live_cr_safety_v1 import run_hedge_line_cancel_replace_safe

            line = resolve_preview_line(self.preview, live_line_ref=line_ref, sim_drawing_id=sim_drawing_id)
            ref = str(line.get("live_line_ref") or "")
            mapped = self._order_map.get(ref) or {}
            oid = existing_order_id or mapped.get("order_id")
            link = mapped.get("order_link_id")
            old = Decimal(str(line.get("trigger_price_exchange") or "0"))
            new_px = Decimal(str(new_trigger))
            doc = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or {
                "symbol": self.symbol,
                "live_setup_id": self.live_setup_id,
            }
            if str(line.get("hedge_action") or "") == "hedge_close_25":
                from .hlm_live_partial_tp_amend_gate_v1 import partial_tp_native_amend_enabled

                lc = dict(doc.get("hedge_lifecycle_p1hfg") or {})
                tp_ack = bool(lc.get("tp_ack"))
                tp_state = str(lc.get("tp_state") or "")
                if tp_ack or tp_state in ("TP_ACTIVE", "TP_SUBMITTED", "TP_SUBMITTING"):
                    reason = (
                        "partial_tp_native_amend_required"
                        if partial_tp_native_amend_enabled()
                        else "real_partial_tp_amend_blocked_no_safe_path"
                    )
                    msg = (
                        "Partial TP cancel/replace blocked; use native partial TP amend drag when armed."
                        if partial_tp_native_amend_enabled()
                        else (
                            "Active exchange partial TP cannot be amended safely; "
                            "chart line not updated on exchange (P1HFL-E BLOCKED)"
                        )
                    )
                    return {
                        "ok": False,
                        "blocked": True,
                        "reason": reason,
                        "message": msg,
                        "actual_exchange_writes": 0,
                        "line": line,
                        "hedge_lifecycle_p1hfg": lc,
                    }

            def _persist(d: dict[str, Any]) -> None:
                save_real_session(d, root=self.exec_root)

            out = run_hedge_line_cancel_replace_safe(
                preview=self.preview,
                line=line,
                line_ref=ref,
                old_trigger=old,
                new_trigger=new_px,
                body=body,
                order_id=str(oid) if oid else None,
                order_link_id=str(link) if link else None,
                executor=self.executor,
                symbol=self.symbol,
                base_setup_id=self.base_setup_id,
                submit_line_fn=lambda **kw: self.submit_line_order(live_line_ref=ref, body=kw.get("body")),
                session_doc=doc,
                persist_session=_persist,
            )
            if out.get("cancel"):
                self._audit(
                    "line_cancel_replace_cancel",
                    setup_id=self.base_setup_id,
                    drawing_id=line.get("sim_drawing_id"),
                    live_line_ref=ref,
                    order_id=oid,
                    order_link_id=link,
                    cancellation=out.get("cancel"),
                    terminal=out.get("terminal"),
                )
            save_preview(self.preview, root=self.preview_root)
            self._persist()
            return out

    def cancel_line_order(self, *, live_line_ref: str) -> dict[str, Any]:
        from contextlib import nullcontext

        from .hlm_entry_cancel_timing_v1 import current_cancel_timing, entry_cancel_timing_scope
        from .hlm_live_entry_cancel_v1 import apply_entry_cancel_terminal_outcome

        if not real_execution_armed():
            return {"ok": False, "blocked": True, "reason": "real_execution_locked", "actual_exchange_writes": 0}

        timing_outer = current_cancel_timing()
        ctx = entry_cancel_timing_scope() if timing_outer is None else nullcontext()
        with ctx as timing_span:
            timing = timing_outer or timing_span
            timing.mark("cancel_request")
            with serialized_setup(self.symbol, self.live_setup_id):
                timing.mark("lock_acquired")
                doc = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or {}
                self._order_map = dict(doc.get("order_map") or self._order_map)
                if doc.get("entry_cancel_inflight"):
                    out = {
                        "ok": False,
                        "blocked": True,
                        "reason": "entry_cancel_inflight",
                        "actual_exchange_writes": 0,
                    }
                    out["entry_cancel_timing"] = timing.to_dict()
                    return out
                if doc.get("entry_amend_inflight"):
                    out = {
                        "ok": False,
                        "blocked": True,
                        "reason": "entry_amend_inflight",
                        "actual_exchange_writes": 0,
                    }
                    out["entry_cancel_timing"] = timing.to_dict()
                    return out
                mapped = dict(self._order_map.get(live_line_ref) or {})
                oid = mapped.get("order_id")
                link = mapped.get("order_link_id")
                if not oid and not link:
                    return {"ok": False, "error": "no_mapped_order", "actual_exchange_writes": 0}
                doc["entry_cancel_inflight"] = True
                save_real_session(doc, root=self.exec_root)
                timing.mark("cancel_inflight_persisted")
                cancel_out = self.executor.cancel_setup_order(
                    symbol=self.symbol,
                    setup_id=self.base_setup_id,
                    order_id=str(oid) if oid else None,
                    order_link_id=str(link) if link else None,
                )
                timing.note_rest_write(int(cancel_out.get("actual_exchange_writes") or 0))
                timing.mark("exchange_ack")
                if cancel_out.get("terminal_confirmed") or (cancel_out.get("terminal") or {}).get(
                    "terminal_confirmed"
                ):
                    timing.mark("terminal_confirmed")
                doc = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or {}
                self._order_map = dict(doc.get("order_map") or self._order_map)
                outcome = apply_entry_cancel_terminal_outcome(
                    symbol=self.symbol,
                    live_setup_id=self.live_setup_id,
                    live_line_ref=live_line_ref,
                    session=doc,
                    preview=self.preview,
                    preview_root=self.preview_root,
                    exec_root=self.exec_root,
                    executor=self.executor,
                    cancel_exchange_result=cancel_out,
                    operator="cancel_line_order",
                )
                timing.mark("session_persisted")
                fresh_doc = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or {}
                self._order_map = dict(fresh_doc.get("order_map") or {})
                self._persist()
                timing_payload = timing.to_dict() if timing is not None else None
                self._audit(
                    "line_delete_cancel",
                    setup_id=self.base_setup_id,
                    live_line_ref=live_line_ref,
                    order_id=oid,
                    order_link_id=link,
                    cancellation=cancel_out,
                    terminal_outcome=outcome,
                    entry_cancel_timing=timing_payload,
                )
                from .hlm_live_entry_coordination_v1 import build_entry_coordination_state
                from .hlm_live_pending_entry_v1 import pending_entry_session_active

                fresh = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or {}
                outcome["entry_coordination"] = build_entry_coordination_state(fresh)
                outcome["pending_entry_session_active"] = pending_entry_session_active(fresh)
                outcome["overlay_refresh"] = True
                outcome["entry_cancel_timing"] = timing.to_dict()
                return outcome

    def execute_exit_drag(self, *, leg: str, new_price: str) -> dict[str, Any]:
        if not real_execution_armed():
            plan = self.executor.execute_exit_drag(
                symbol=self.symbol,
                setup_id=self.base_setup_id,
                leg=leg,
                new_price=Decimal(str(new_price)),
                long_qty=Decimal("0"),
                short_qty=Decimal("0"),
            )
            return {"ok": False, "blocked": True, "prepare_only": True, "plan": plan, "actual_exchange_writes": 0}
        rec = self.executor.reconcile_positions(symbol=self.symbol)
        from .hlm_live_real_emergency_v1 import _qtys_from_reconcile

        long_q, short_q = _qtys_from_reconcile(rec, symbol=self.symbol)
        out = self.executor.execute_exit_drag(
            symbol=self.symbol,
            setup_id=self.base_setup_id,
            leg=leg,
            new_price=Decimal(str(new_price)),
            long_qty=long_q,
            short_qty=short_q,
        )
        exchange_succeeded = bool(out.get("ok"))
        if not exchange_succeeded:
            enriched = dict(out)
            enriched["exchange_succeeded"] = False
            enriched["projection_ok"] = False
            self._audit("exit_drag", setup_id=self.base_setup_id, leg=leg, price=new_price, result=enriched)
            return enriched

        from .hlm_instrument_precision_v1 import format_trade_price, round_trade_price

        px_s = format_trade_price(self.symbol, round_trade_price(self.symbol, Decimal(str(new_price))))
        pre_doc = load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or {}
        applied_rev = out.get("composite_exit_revision") or pre_doc.get("applied_exit_revision")
        from .hlm_live_be_exit_operator_persist_v1 import _persist_operator_exit_leg_session

        session_persist = _persist_operator_exit_leg_session(
            self.symbol,
            self.live_setup_id,
            leg=leg,
            leg_row=dict((pre_doc.get("exit_legs") or {}).get(leg) or {}),
            confirmed_price=px_s,
            applied_exit_revision=str(applied_rev) if applied_rev else None,
            exec_root=self.exec_root,
            out_submit=out,
            executor=self.executor,
        )
        session_after = (
            load_real_session(self.symbol, self.live_setup_id, root=self.exec_root) or {}
            if session_persist.get("ok")
            else pre_doc
        )
        leg_row = dict((session_after.get("exit_legs") or {}).get(leg) or {})
        enriched: dict[str, Any] = dict(out)
        enriched["exchange_succeeded"] = True
        enriched["projection_ok"] = bool(session_persist.get("ok"))
        enriched["session_persist"] = session_persist
        enriched["ok"] = True
        enriched["confirmed_price"] = leg_row.get("exchange_confirmed_price") or leg_row.get("confirmed_price") or px_s
        enriched["exit_legs"] = session_after.get("exit_legs")
        enriched["state_revision"] = session_persist.get("state_revision") or session_after.get("state_revision")
        if not session_persist.get("ok"):
            enriched["session_persist_warning"] = session_persist.get("reason") or "session_persist_failed"
        self._audit("exit_drag", setup_id=self.base_setup_id, leg=leg, price=new_price, result=enriched)
        return enriched


def real_session_active(symbol: str, live_setup_id: str) -> bool:
    doc = load_real_session(symbol, live_setup_id)
    return bool(doc and doc.get("real_session_active"))