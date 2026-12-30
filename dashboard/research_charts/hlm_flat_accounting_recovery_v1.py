"""Exchange-flat terminal with deferred generation archival until execution accounting completes."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_order_authority_v1 import get_order_observation, ingest_ws_order_row, observation_lifecycle_evidence
from .hlm_setup_actions_v1 import HEDGE_FINAL_CLOSE, MAIN_LONG_CLOSE, MAIN_SHORT_CLOSE
from .hlm_worker_execution_accounting_recovery_v1 import (
    accounting_deficit_for_owned_order,
    ledger_exec_qty_for_order,
    recover_owned_order_executions,
)

_EXIT_LEG_ACTIONS: tuple[tuple[str, str], ...] = (
    ("long_tp", MAIN_LONG_CLOSE),
    ("short_tp", MAIN_SHORT_CLOSE),
    ("short_sl", HEDGE_FINAL_CLOSE),
    ("long_sl", HEDGE_FINAL_CLOSE),
)

FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS = "FLAT_EXCHANGE_FLAT_ACCOUNTING_RECOVERY_PENDING"


def _sync_state_revision_from_disk(
    session: dict[str, Any],
    *,
    symbol: str,
    live_setup_id: str,
    root: Any,
) -> None:
    from .hlm_live_real_store_v1 import load_real_session

    on_disk = load_real_session(symbol, live_setup_id, root=root) or {}
    if on_disk.get("state_revision") is not None:
        session["state_revision"] = on_disk["state_revision"]


def live_entry_mapping_with_rest_confirm(
    mapped: dict[str, Any],
    rest_confirm: dict[str, Any] | None,
) -> dict[str, Any]:
    """Augment live-entry order_map row with REST create-confirm execution evidence."""
    out = dict(mapped)
    confirm = dict(rest_confirm or {})
    if confirm.get("filled_during_create"):
        out["exchange_status"] = "Filled"
    else:
        norm = str(
            confirm.get("normalized_status") or confirm.get("order_status") or confirm.get("status") or ""
        ).strip()
        low = norm.lower()
        if low == "filled":
            out["exchange_status"] = "Filled"
        elif low in ("partiallyfilled", "partially_filled"):
            out["exchange_status"] = "PartiallyFilled"
        elif norm:
            out["exchange_status"] = norm
    cum = confirm.get("cumExecQty")
    if cum in (None, ""):
        cum = confirm.get("cum_exec_qty")
    if cum not in (None, ""):
        out["cum_exec_qty"] = str(cum)
    return out


def try_recover_live_entry_executions_after_rest_confirm(
    *,
    symbol: str,
    hedge_setup_id: str,
    session: dict[str, Any],
    executor: Any,
    rest_confirm: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """After REST-confirmed market entry, backfill worker ledger via execution/list recovery."""
    if str(session.get("entry_submit_status") or "") != "ORDER_CONFIRMED":
        return {"ok": True, "skipped": "entry_not_order_confirmed"}
    if not session.get("real_session_active"):
        return {"ok": True, "skipped": "session_not_live"}
    mapped = dict((session.get("order_map") or {}).get(LIVE_ENTRY_REF) or {})
    if not str(mapped.get("order_id") or "").strip():
        return {"ok": True, "skipped": "no_entry_order_id"}
    mapped = live_entry_mapping_with_rest_confirm(mapped, rest_confirm)
    session_work = dict(session)
    order_map = dict(session_work.get("order_map") or {})
    order_map[LIVE_ENTRY_REF] = mapped
    session_work["order_map"] = order_map
    sym = symbol.upper()
    sid = str(session_work.get("live_setup_id") or f"{hedge_setup_id}-live")
    from .hlm_live_real_worker_bridge_v1 import get_engine

    engine = get_engine(symbol=sym, setup_id=sid)
    st = engine.ensure_setup(sym, hedge_setup_id)
    tg = session_work.get("trade_generation")
    if tg is not None:
        try:
            st.recorded_trade_generation = int(tg)
        except (TypeError, ValueError):
            pass
    obs = _observation_for_mapped_order(session_work, symbol=sym, ref=LIVE_ENTRY_REF, mapped=mapped)
    deficit = accounting_deficit_for_owned_order(
        observation=obs,
        worker_state=st,
        session_doc=session_work,
    )
    if not deficit.get("needs_recovery"):
        return {"ok": True, "skipped": "no_accounting_deficit", "deficit": deficit}
    from .hlm_order_authority_integration_v1 import resolve_order_ownership

    own = resolve_order_ownership(obs, session_doc=session_work)
    rec = recover_owned_order_executions(
        engine,
        st,
        symbol=sym,
        session_doc=session_work,
        observation=obs,
        executor=executor,
        ownership=own,
    )
    return {"ok": True, "entry_execution_recovery": rec, "deficit_before": deficit}


def _observation_for_mapped_order(session: dict[str, Any], *, symbol: str, ref: str, mapped: dict[str, Any]) -> dict[str, Any]:
    oid = str(mapped.get("order_id") or "").strip()
    obs = get_order_observation(symbol=symbol, order_id=oid) if oid else None
    if obs:
        return obs
    row = {
        "symbol": symbol.upper(),
        "orderId": oid,
        "orderLinkId": mapped.get("order_link_id"),
        "orderStatus": mapped.get("exchange_status") or "Filled",
        "cumExecQty": mapped.get("ws_cum_exec_qty") or mapped.get("cum_exec_qty"),
        "qty": mapped.get("hedge_qty") or mapped.get("qty"),
        "updatedTime": mapped.get("ws_updated_time_ms") or "0",
    }
    ing = ingest_ws_order_row(row)
    return dict(ing.get("observation") or {})


def _observation_for_bound_exit_leg(
    session: dict[str, Any],
    *,
    symbol: str,
    leg_key: str,
    row: dict[str, Any],
) -> dict[str, Any]:
    oid = str(row.get("order_id") or "").strip()
    if not oid:
        return {}
    obs = get_order_observation(symbol=symbol, order_id=oid)
    if obs:
        return obs
    oa = (session.get("order_authority") or {}).get("by_order_id") or {}
    oa_row = dict(oa.get(oid) or {})
    if oa_row:
        return dict(oa_row)
    idx = row.get("position_idx")
    side = "Sell" if leg_key in ("long_tp", "long_sl") else "Buy"
    stop = "TakeProfit" if leg_key in ("long_tp", "short_tp") else "StopLoss"
    synth = {
        "symbol": symbol.upper(),
        "orderId": oid,
        "orderLinkId": "",
        "orderStatus": row.get("ws_order_status") or "Filled",
        "cumExecQty": row.get("ws_cum_exec_qty"),
        "qty": row.get("qty"),
        "positionIdx": idx,
        "side": side,
        "stopOrderType": stop,
        "triggerPrice": row.get("ws_trigger_price") or row.get("exchange_confirmed_price"),
        "updatedTime": row.get("ws_updated_time_ms") or "0",
    }
    ing = ingest_ws_order_row(synth)
    return dict(ing.get("observation") or {})


def accounting_deficits_for_session(
    session: dict[str, Any],
    worker_state: Any,
    *,
    symbol: str,
) -> list[dict[str, Any]]:
    sym = symbol.upper()
    tg = session.get("trade_generation")
    out: list[dict[str, Any]] = []
    if worker_state.recorded_trade_generation is not None and tg is not None:
        if int(worker_state.recorded_trade_generation) != int(tg):
            return [{"reason": "stale_worker_trade_generation", "trade_generation": tg}]
    for ref, mapped in (session.get("order_map") or {}).items():
        if not isinstance(mapped, dict):
            continue
        oid = str(mapped.get("order_id") or "").strip()
        if not oid:
            continue
        obs = _observation_for_mapped_order(session, symbol=sym, ref=str(ref), mapped=mapped)
        if not obs:
            continue
        lc = observation_lifecycle_evidence(obs)
        if lc.get("order_status") not in ("Filled", "PartiallyFilled") and not lc.get("is_filled"):
            continue
        deficit = accounting_deficit_for_owned_order(
            observation=obs,
            worker_state=worker_state,
            session_doc=session,
        )
        if deficit.get("needs_recovery"):
            out.append(
                {
                    "live_line_ref": ref,
                    "order_id": oid,
                    **deficit,
                }
            )
    exit_legs = session.get("exit_legs") or {}
    if isinstance(exit_legs, dict):
        for leg_key, action in _EXIT_LEG_ACTIONS:
            row = exit_legs.get(leg_key)
            if not isinstance(row, dict):
                continue
            if not row.get("native_order_bound"):
                continue
            oid = str(row.get("order_id") or "").strip()
            if not oid:
                continue
            obs = _observation_for_bound_exit_leg(session, symbol=sym, leg_key=leg_key, row=row)
            if not obs:
                continue
            lc = observation_lifecycle_evidence(obs)
            if lc.get("order_status") not in ("Filled", "PartiallyFilled") and not lc.get("is_filled"):
                continue
            deficit = accounting_deficit_for_owned_order(
                observation=obs,
                worker_state=worker_state,
                session_doc=session,
            )
            if deficit.get("needs_recovery"):
                out.append(
                    {
                        "exit_leg": leg_key,
                        "action": action,
                        "order_id": oid,
                        **deficit,
                    }
                )
    return out


def try_recover_session_accounting_deficits(
    engine: Any,
    worker_state: Any,
    session: dict[str, Any],
    *,
    symbol: str,
    executor: Any | None,
) -> dict[str, Any]:
    sym = symbol.upper()
    remaining_before = accounting_deficits_for_session(session, worker_state, symbol=sym)
    applied: list[dict[str, Any]] = []
    for item in list(remaining_before):
        from .hlm_order_authority_integration_v1 import resolve_order_ownership

        exit_leg = item.get("exit_leg")
        if exit_leg:
            row = dict((session.get("exit_legs") or {}).get(str(exit_leg)) or {})
            obs = _observation_for_bound_exit_leg(session, symbol=sym, leg_key=str(exit_leg), row=row)
        else:
            ref = item.get("live_line_ref")
            mapped = dict((session.get("order_map") or {}).get(ref) or {})
            obs = _observation_for_mapped_order(session, symbol=sym, ref=str(ref), mapped=mapped)
        own = resolve_order_ownership(obs, session_doc=session)
        rec = recover_owned_order_executions(
            engine,
            worker_state,
            symbol=sym,
            session_doc=session,
            observation=obs,
            executor=executor,
            ownership=own,
        )
        applied.append({"order_id": item.get("order_id"), **rec})
    remaining_after = accounting_deficits_for_session(session, worker_state, symbol=sym)
    out = {
        "ok": True,
        "recovered_attempts": applied,
        "remaining_deficits": remaining_after,
        "accounting_complete": len(remaining_after) == 0,
    }
    try:
        from .hlm_execution_trace_obs_v1 import emit_flat_accounting_lifecycle

        emit_flat_accounting_lifecycle(
            phase="recovery_attempt",
            symbol=sym,
            live_setup_id=str(session.get("live_setup_id") or "") or None,
            payload={
                "trade_generation": session.get("trade_generation"),
                "deficits_before": remaining_before,
                "recovered_attempts": applied,
                "remaining_deficits": remaining_after,
                "accounting_complete": out["accounting_complete"],
                "order_map_retained": bool(session.get("order_map")),
            },
        )
    except Exception:
        pass
    return out


def session_accounting_recovery_pending(session: dict[str, Any] | None) -> bool:
    if not session:
        return False
    return str(session.get("entry_submit_status") or "") == FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS


def apply_exchange_flat_accounting_pending(
    session: dict[str, Any],
    *,
    preview: dict[str, Any] | None,
    mapping: dict[str, Any],
    meta: dict[str, Any],
    exchange_snapshot: dict[str, Any] | None,
    worker_accounting: dict[str, Any] | None,
    remaining_deficits: list[dict[str, Any]],
) -> None:
    """Exchange is flat; defer trade_generation advance until ledger catches up."""
    from .hlm_live_flat_position_reconcile_v1 import (
        FLAT_OUTCOME,
        _terminalize_hedge_lifecycle_on_flat,
        _utc_stamp,
    )

    tg = int(session.get("trade_generation") or 1)
    if exchange_snapshot:
        _terminalize_hedge_lifecycle_on_flat(session, exchange_snapshot=exchange_snapshot)
    session["accounting_recovery_pending"] = {
        "trade_generation": tg,
        "preserved_at": _utc_stamp(),
        "exchange_snapshot": exchange_snapshot,
        "worker_accounting_at_pending": worker_accounting,
        "remaining_deficits": remaining_deficits,
        "entry_mapping": dict(mapping),
    }
    session["real_session_active"] = False
    session["pending_entry_session_active"] = False
    session["entry_submit_status"] = FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS
    session["entry_terminal_outcome"] = FLAT_OUTCOME
    session["exchange_flat_accounting_incomplete"] = True
    session.pop("confirmed_position_snapshot", None)
    if preview is not None:
        from .hlm_hedge_schema_v1 import EXECUTION_STATUS_DRAFT

        preview["real_session_active"] = False
        ref = dict(preview.get("exchange_snapshot_ref") or {})
        ref["long_qty"] = "0"
        ref["short_qty"] = "0"
        preview["exchange_snapshot_ref"] = ref
        rd = dict(preview.get("readiness") or {})
        rd["long_size"] = "0"
        rd["short_size"] = "0"
        preview["readiness"] = rd
    try:
        from .hlm_execution_trace_obs_v1 import emit_flat_accounting_lifecycle

        emit_flat_accounting_lifecycle(
            phase="accounting_recovery_pending",
            symbol=str(session.get("symbol") or "") or None,
            live_setup_id=str(session.get("live_setup_id") or "") or None,
            payload={
                "trade_generation_retained": tg,
                "order_map_retained": bool(session.get("order_map")),
                "entry_submit_status": session.get("entry_submit_status"),
                "real_session_active": session.get("real_session_active"),
                "remaining_deficits": remaining_deficits,
                "physical_long_qty": (exchange_snapshot or {}).get("long_qty"),
                "physical_short_qty": (exchange_snapshot or {}).get("short_qty"),
                "generation_advanced": False,
            },
        )
    except Exception:
        pass


def accounting_recovery_complete(worker_state: Any, session: dict[str, Any], *, symbol: str) -> bool:
    return len(accounting_deficits_for_session(session, worker_state, symbol=symbol)) == 0


def maybe_finalize_flat_accounting_recovery_at_worker_tick(
    *,
    symbol: str,
    live_setup_id: str,
    executor: Any | None,
    session_doc: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """After exchange-flat release, complete ledger recovery then run full session archival."""
    from .hlm_live_flat_position_reconcile_v1 import FLAT_OUTCOME, _apply_flat_session_release, _entry_row, _utc_stamp
    from .hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir, save_real_session
    from .hlm_live_store_v1 import load_preview, resolve_live_preview_dir, save_preview
    from .hlm_worker_engine_v1 import HlmWorkerEngine

    sym = symbol.upper()
    root = resolve_real_exec_dir()
    session = dict(load_real_session(sym, live_setup_id, root=root) or session_doc or {})
    if not session_accounting_recovery_pending(session):
        return None
    try:
        from .hlm_private_ws_readiness_v1 import readiness_from_status

        if readiness_from_status().get("message_queue_overflow_unresolved"):
            try:
                from .hlm_execution_trace_obs_v1 import emit_flat_accounting_lifecycle

                emit_flat_accounting_lifecycle(
                    phase="overflow_blocks_retirement",
                    symbol=sym,
                    live_setup_id=live_setup_id,
                    payload={"trade_generation": session.get("trade_generation")},
                )
            except Exception:
                pass
            return {
                "ok": False,
                "skipped": "message_queue_overflow_unresolved",
                "finalized": False,
                "accounting_recovery_pending": True,
            }
    except Exception:
        pass
    try:
        from .hlm_execution_trace_obs_v1 import emit_flat_accounting_lifecycle

        emit_flat_accounting_lifecycle(
            phase="finalize_tick_start",
            symbol=sym,
            live_setup_id=live_setup_id,
            payload={
                "trade_generation": session.get("trade_generation"),
                "entry_submit_status": session.get("entry_submit_status"),
                "order_map_retained": bool(session.get("order_map")),
            },
        )
    except Exception:
        pass

    base = live_setup_id.replace("-live", "")
    engine = HlmWorkerEngine()
    engine._require_full = True
    st = engine.ensure_setup(sym, base)
    pending_tg = (session.get("accounting_recovery_pending") or {}).get("trade_generation")
    if pending_tg is not None:
        st.recorded_trade_generation = int(pending_tg)
    rec = try_recover_session_accounting_deficits(
        engine,
        st,
        session,
        symbol=sym,
        executor=executor,
    )
    from .hlm_worker_external_position_closure_v1 import recover_attributed_external_position_closures

    ext = recover_attributed_external_position_closures(
        engine, st, session, symbol=sym, executor=executor
    )
    out: dict[str, Any] = {
        "ok": True,
        "accounting_recovery_tick": True,
        "recovery_attempt": rec,
        "external_closure_recovery": ext,
    }
    if not accounting_recovery_complete(st, session, symbol=sym):
        out["accounting_recovery_pending"] = True
        out["remaining_deficits"] = accounting_deficits_for_session(session, st, symbol=sym)
        _sync_state_revision_from_disk(session, symbol=sym, live_setup_id=live_setup_id, root=root)
        save_real_session(session, root=root)
        try:
            from .hlm_execution_trace_obs_v1 import emit_flat_accounting_lifecycle

            emit_flat_accounting_lifecycle(
                phase="recovery_failed_or_incomplete",
                symbol=sym,
                live_setup_id=live_setup_id,
                payload={
                    "trade_generation": session.get("trade_generation"),
                    "remaining_deficits": out["remaining_deficits"],
                    "generation_advanced": False,
                    "finalized": False,
                },
            )
        except Exception:
            pass
        return out

    ledger_not_flat = (
        st.accounting is not None and (st.accounting.long_qty > 0 or st.accounting.short_qty > 0)
    )
    if ledger_not_flat:
        from hlm.reconciliation.flat_position_lifecycle import (
            _archive_historical_ledger_residual_before_release,
            _ledger_residual_only_deficits,
            _position_authority_exchange_flat_aligned,
            worker_ledger_residual_qtys,
        )

        from .hlm_live_flat_position_reconcile_v1 import (
            _resolve_position_authority,
            assess_flat_release_eligibility,
            build_flat_reconcile_snapshot,
        )

        snap = build_flat_reconcile_snapshot(symbol=sym, live_setup_id=live_setup_id, session=session)
        pa = _resolve_position_authority(session, symbol=sym, live_setup_id=live_setup_id)
        acct = {
            "long_qty": format(st.accounting.long_qty, "f"),
            "short_qty": format(st.accounting.short_qty, "f"),
        }
        elig = assess_flat_release_eligibility(
            session=session,
            exchange_snapshot=snap,
            position_authority=pa,
            worker_accounting=acct,
            worker_state=st,
        )
        if not elig.get("ok"):
            out["accounting_recovery_pending"] = True
            out["reason"] = elig.get("reason") or "worker_ledger_not_flat_after_recovery"
            out["ledger_long_qty"] = acct["long_qty"]
            out["ledger_short_qty"] = acct["short_qty"]
            out["flat_release_eligibility"] = elig
            _sync_state_revision_from_disk(session, symbol=sym, live_setup_id=live_setup_id, root=root)
            save_real_session(session, root=root)
            return out

        remaining_deficits = list(elig.get("accounting_deficits") or [])
        long_ex = Decimal(str(snap.get("long_qty") or "0"))
        short_ex = Decimal(str(snap.get("short_qty") or "0"))
        if long_ex <= 0 and short_ex <= 0:
            residual = worker_ledger_residual_qtys(st)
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
        symbol_flat_ledger_residual_only = (
            _position_authority_exchange_flat_aligned(pa, snap)
            and _ledger_residual_only_deficits(remaining_deficits)
        )
        if not symbol_flat_ledger_residual_only:
            out["accounting_recovery_pending"] = True
            out["reason"] = "worker_ledger_not_flat_after_recovery"
            out["ledger_long_qty"] = acct["long_qty"]
            out["ledger_short_qty"] = acct["short_qty"]
            if remaining_deficits:
                out["remaining_deficits"] = remaining_deficits
            _sync_state_revision_from_disk(session, symbol=sym, live_setup_id=live_setup_id, root=root)
            save_real_session(session, root=root)
            return out

        _archive_historical_ledger_residual_before_release(
            session,
            exchange_snapshot=snap,
            worker_accounting=acct,
            remaining_deficits=remaining_deficits,
            worker_state=st,
        )
        out["mode"] = "accounting_pending_symbol_flat_release_with_ledger_residual_archived"
        out["remaining_deficits_archived"] = list(remaining_deficits)

    pending = dict(session.get("accounting_recovery_pending") or {})
    mapping = dict(pending.get("entry_mapping") or _entry_row(session) or {})
    meta: dict[str, Any] = {
        "outcome": FLAT_OUTCOME,
        **mapping,
        "finalized_after_accounting_recovery": True,
        "finalized_at": _utc_stamp(),
    }
    preview = load_preview(sym, live_setup_id, root=resolve_live_preview_dir())
    _apply_flat_session_release(
        session,
        preview=preview,
        mapping=mapping,
        meta=meta,
        exchange_snapshot=pending.get("exchange_snapshot"),
    )
    session.pop("accounting_recovery_pending", None)
    session.pop("exchange_flat_accounting_incomplete", None)
    _sync_state_revision_from_disk(session, symbol=sym, live_setup_id=live_setup_id, root=root)
    save_real_session(session, root=root)
    if preview is not None:
        save_preview(preview, root=resolve_live_preview_dir())
    out["finalized"] = True
    out["trade_generation"] = session.get("trade_generation")
    out["entry_submit_status"] = session.get("entry_submit_status")
    try:
        from .hlm_execution_trace_obs_v1 import emit_flat_accounting_lifecycle

        emit_flat_accounting_lifecycle(
            phase="final_retirement",
            symbol=sym,
            live_setup_id=live_setup_id,
            payload={
                "trade_generation": session.get("trade_generation"),
                "entry_submit_status": session.get("entry_submit_status"),
                "finalized": True,
                "generation_advanced": True,
                "durable_archival": True,
            },
        )
    except Exception:
        pass
    return out