"""REAL partial TP — native /v5/order/amend triggerPrice (gated, hedge-amend baseline)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_instrument_precision_v1 import format_trade_price, round_trade_price
from .hlm_live_hedge_trigger_amend_confirm_v1 import confirm_hedge_conditional_trigger_amend
from .hlm_live_partial_tp_amend_fill_evidence_v1 import (
    terminal_fill_evidence_provider,
    worker_fill_rows_for_symbol,
)
from .hlm_live_partial_tp_amend_preflight_v1 import partial_tp_amend_preflight
from .hlm_live_real_store_v1 import load_real_session, mutate_real_session


def execute_partial_tp_native_trigger_amend(
    sess: Any,
    *,
    live_line_ref: str,
    line: dict[str, Any],
    new_trigger: str,
    mapped_order_id: str | None,
    short_qty: Decimal | None = None,
) -> dict[str, Any]:
    from .hlm_live_real_session_v1 import real_execution_armed
    from .hlm_setup_cooperative_yield_v1 import personal_amend_lock

    if not real_execution_armed():
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.CHART,
                event_name='partial_tp_native_amend_outcome',
                message='partial tp native amend outcome',
                decision="returning",
                inputs={
                        "symbol": sym,
                        "live_setup_id": sess.live_setup_id,
                        "live_line_ref": ref,
                        "requested_trigger": str(new_trigger),
                        "order_id": locals().get("oid"),
                    },
                result={
                        "branch": 'if: not real_execution_armed()',
                        "preflight_ok":
                            (locals().get("pre") or {}).get("ok"),
                        "preflight_reason":
                            (locals().get("pre") or {}).get("reason"),
                        "old_trigger": str(locals().get("old_tr")),
                        "rounded_trigger": str(locals().get("rounded")),
                        "authorized":
                            (locals().get("gate") or {}).get("authorized"),
                        "authorization_reason":
                            (locals().get("gate") or {}).get("reason"),
                        "actual_exchange_writes": locals().get("writes", 0),
                        "confirmed":
                            (locals().get("confirm") or {}).get("confirmed"),
                        "confirmation_reason":
                            (locals().get("confirm") or {}).get("reason"),
                        "confirmed_price": str(locals().get("confirmed_px")),
                        "terminal_fill_during_amend":
                            (locals().get("confirm") or {}).get(
                                "amend_superseded_by_terminal_fill"
                            ),
                    },
            )
        except Exception:
            pass
        return {"ok": False, "blocked": True, "reason": "real_execution_locked", "actual_exchange_writes": 0}

    sym = sess.symbol
    ref = str(live_line_ref or "")
    pre = partial_tp_amend_preflight(
        symbol=sym,
        session=load_real_session(sym, sess.live_setup_id, root=sess.exec_root) or {},
        line=line,
        live_line_ref=ref,
        new_trigger_raw=Decimal(str(new_trigger)),
        short_qty=short_qty,
    )
    if not pre.get("ok"):
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.CHART,
                event_name='partial_tp_native_amend_outcome',
                message='partial tp native amend outcome',
                decision="returning",
                inputs={
                        "symbol": sym,
                        "live_setup_id": sess.live_setup_id,
                        "live_line_ref": ref,
                        "requested_trigger": str(new_trigger),
                        "order_id": locals().get("oid"),
                    },
                result={
                        "branch": "if: not pre.get('ok')",
                        "preflight_ok":
                            (locals().get("pre") or {}).get("ok"),
                        "preflight_reason":
                            (locals().get("pre") or {}).get("reason"),
                        "old_trigger": str(locals().get("old_tr")),
                        "rounded_trigger": str(locals().get("rounded")),
                        "authorized":
                            (locals().get("gate") or {}).get("authorized"),
                        "authorization_reason":
                            (locals().get("gate") or {}).get("reason"),
                        "actual_exchange_writes": locals().get("writes", 0),
                        "confirmed":
                            (locals().get("confirm") or {}).get("confirmed"),
                        "confirmation_reason":
                            (locals().get("confirm") or {}).get("reason"),
                        "confirmed_price": str(locals().get("confirmed_px")),
                        "terminal_fill_during_amend":
                            (locals().get("confirm") or {}).get(
                                "amend_superseded_by_terminal_fill"
                            ),
                    },
            )
        except Exception:
            pass
        return {**pre, "actual_exchange_writes": 0, "adapter": "native_partial_tp_trigger_amend"}

    oid = str(pre.get("mapped_order_id") or "").strip()
    if mapped_order_id and str(mapped_order_id) != oid:
        return {
            "ok": False,
            "blocked": True,
            "reason": "partial_tp_order_mismatch",
            "actual_exchange_writes": 0,
        }
    rounded = format_trade_price(sym, round_trade_price(sym, Decimal(str(new_trigger))))

    with personal_amend_lock(sym, sess.live_setup_id, kind="partial_tp_native_trigger") as _amend_req:
        if not _amend_req.acquired:
            try:
                from hlm.observability import ComponentId, log_decision
                log_decision(
                    ComponentId.CHART,
                    event_name='partial_tp_native_amend_outcome',
                    message='partial tp native amend outcome',
                    decision="returning",
                    inputs={
                            "symbol": sym,
                            "live_setup_id": sess.live_setup_id,
                            "live_line_ref": ref,
                            "requested_trigger": str(new_trigger),
                            "order_id": locals().get("oid"),
                        },
                    result={
                            "branch": 'if: not _amend_req.acquired',
                            "preflight_ok":
                                (locals().get("pre") or {}).get("ok"),
                            "preflight_reason":
                                (locals().get("pre") or {}).get("reason"),
                            "old_trigger": str(locals().get("old_tr")),
                            "rounded_trigger": str(locals().get("rounded")),
                            "authorized":
                                (locals().get("gate") or {}).get("authorized"),
                            "authorization_reason":
                                (locals().get("gate") or {}).get("reason"),
                            "actual_exchange_writes": locals().get("writes", 0),
                            "confirmed":
                                (locals().get("confirm") or {}).get("confirmed"),
                            "confirmation_reason":
                                (locals().get("confirm") or {}).get("reason"),
                            "confirmed_price": str(locals().get("confirmed_px")),
                            "terminal_fill_during_amend":
                                (locals().get("confirm") or {}).get(
                                    "amend_superseded_by_terminal_fill"
                                ),
                        },
                )
            except Exception:
                pass
            return {
                "ok": False,
                "blocked": True,
                "reason": _amend_req.blocked_reason,
                "actual_exchange_writes": 0,
                "adapter": "native_partial_tp_trigger_amend",
            }
        doc = load_real_session(sym, sess.live_setup_id, root=sess.exec_root) or {}
        mapped = (doc.get("order_map") or {}).get(ref) or {}
        pre = partial_tp_amend_preflight(
            symbol=sym,
            session=doc,
            line=line,
            live_line_ref=ref,
            new_trigger_raw=new_trigger,
            short_qty=short_qty,
        )
        if not pre.get("ok"):
            return {**pre, "actual_exchange_writes": 0}
        if str(pre.get("mapped_order_id") or "") != oid:
            return {
                "ok": False,
                "blocked": True,
                "reason": "partial_tp_order_mismatch",
                "actual_exchange_writes": 0,
            }
        old_tr = mapped.get("confirmed_trigger_price") or line.get("trigger_price_exchange")
        if old_tr and str(old_tr) == str(rounded):
            try:
                from hlm.observability import ComponentId, log_decision
                log_decision(
                    ComponentId.CHART,
                    event_name='partial_tp_native_amend_outcome',
                    message='partial tp native amend outcome',
                    decision="returning",
                    inputs={
                            "symbol": sym,
                            "live_setup_id": sess.live_setup_id,
                            "live_line_ref": ref,
                            "requested_trigger": str(new_trigger),
                            "order_id": locals().get("oid"),
                        },
                    result={
                            "branch": 'if: old_tr and str(old_tr) == str(rounded)',
                            "preflight_ok":
                                (locals().get("pre") or {}).get("ok"),
                            "preflight_reason":
                                (locals().get("pre") or {}).get("reason"),
                            "old_trigger": str(locals().get("old_tr")),
                            "rounded_trigger": str(locals().get("rounded")),
                            "authorized":
                                (locals().get("gate") or {}).get("authorized"),
                            "authorization_reason":
                                (locals().get("gate") or {}).get("reason"),
                            "actual_exchange_writes": locals().get("writes", 0),
                            "confirmed":
                                (locals().get("confirm") or {}).get("confirmed"),
                            "confirmation_reason":
                                (locals().get("confirm") or {}).get("reason"),
                            "confirmed_price": str(locals().get("confirmed_px")),
                            "terminal_fill_during_amend":
                                (locals().get("confirm") or {}).get(
                                    "amend_superseded_by_terminal_fill"
                                ),
                        },
                )
            except Exception:
                pass
            return {
                "ok": True,
                "skipped": "trigger_unchanged",
                "actual_exchange_writes": 0,
                "adapter": "native_partial_tp_trigger_amend",
            }

        from .hlm_trade_coordinator_v1 import (
            ACTION_ORDER_TRIGGER_AMEND,
            finalize_pending_intent_from_submit_out,
            pending_intent_action_id,
            require_coordinator_write_authorization,
        )

        gate = require_coordinator_write_authorization(
            session_doc=doc,
            symbol=sym,
            live_setup_id=sess.live_setup_id,
            action=ACTION_ORDER_TRIGGER_AMEND,
            open_orders=None,
            open_orders_snapshot_ok=bool(doc.get("open_orders_snapshot_ok", True)),
            preview=None,
            source_path="native_partial_tp_trigger_amend",
        )
        if not gate.get("authorized"):
            try:
                from hlm.observability import ComponentId, log_decision
                log_decision(
                    ComponentId.CHART,
                    event_name='partial_tp_native_amend_outcome',
                    message='partial tp native amend outcome',
                    decision="returning",
                    inputs={
                            "symbol": sym,
                            "live_setup_id": sess.live_setup_id,
                            "live_line_ref": ref,
                            "requested_trigger": str(new_trigger),
                            "order_id": locals().get("oid"),
                        },
                    result={
                            "branch": "if: not gate.get('authorized')",
                            "preflight_ok":
                                (locals().get("pre") or {}).get("ok"),
                            "preflight_reason":
                                (locals().get("pre") or {}).get("reason"),
                            "old_trigger": str(locals().get("old_tr")),
                            "rounded_trigger": str(locals().get("rounded")),
                            "authorized":
                                (locals().get("gate") or {}).get("authorized"),
                            "authorization_reason":
                                (locals().get("gate") or {}).get("reason"),
                            "actual_exchange_writes": locals().get("writes", 0),
                            "confirmed":
                                (locals().get("confirm") or {}).get("confirmed"),
                            "confirmation_reason":
                                (locals().get("confirm") or {}).get("reason"),
                            "confirmed_price": str(locals().get("confirmed_px")),
                            "terminal_fill_during_amend":
                                (locals().get("confirm") or {}).get(
                                    "amend_superseded_by_terminal_fill"
                                ),
                        },
                )
            except Exception:
                pass
            return {
                "ok": False,
                "blocked": True,
                "reason": gate.get("reason") or "coordinator_denied",
                "actual_exchange_writes": 0,
                "adapter": "native_partial_tp_trigger_amend",
                "trade_coordinator_enforcement": gate,
            }

        fill_evidence = terminal_fill_evidence_provider(doc, order_id=oid)
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.CHART,
                event_name='partial_tp_native_amend_dispatched',
                message='partial tp native amend dispatched',
                decision="dispatched",
                inputs={
                "symbol": sym,
                "live_setup_id": sess.live_setup_id,
                "live_line_ref": ref,
                "order_id": oid,
                "requested_trigger": str(new_trigger),
                "rounded_trigger": str(rounded),
                "old_trigger": str(old_tr),
                "action_id": gate.get("action_id"),
                "trade_generation": doc.get("trade_generation"),
            },
                result={},
            )
        except Exception:
            pass
        amend_out = sess.executor.submit_hedge_conditional_trigger_amend(
            symbol=sym,
            order_id=oid,
            trigger_price=rounded,
            order_link_id=str(mapped.get("order_link_id") or pre.get("mapped_order_link_id") or "") or None,
            terminal_fill_evidence=fill_evidence,
        )
        writes = int(amend_out.get("actual_exchange_writes") or 0)
        finalize_pending_intent_from_submit_out(
            session_doc=doc,
            symbol=sym,
            live_setup_id=sess.live_setup_id,
            action=ACTION_ORDER_TRIGGER_AMEND,
            submit_out=amend_out if isinstance(amend_out, dict) else None,
            action_id=pending_intent_action_id(doc, ACTION_ORDER_TRIGGER_AMEND) or gate.get("action_id"),
        )
        if writes <= 0:
            try:
                from hlm.observability import ComponentId, log_decision
                log_decision(
                    ComponentId.CHART,
                    event_name='partial_tp_native_amend_outcome',
                    message='partial tp native amend outcome',
                    decision="returning",
                    inputs={
                            "symbol": sym,
                            "live_setup_id": sess.live_setup_id,
                            "live_line_ref": ref,
                            "requested_trigger": str(new_trigger),
                            "order_id": locals().get("oid"),
                        },
                    result={
                            "branch": 'if: writes <= 0',
                            "preflight_ok":
                                (locals().get("pre") or {}).get("ok"),
                            "preflight_reason":
                                (locals().get("pre") or {}).get("reason"),
                            "old_trigger": str(locals().get("old_tr")),
                            "rounded_trigger": str(locals().get("rounded")),
                            "authorized":
                                (locals().get("gate") or {}).get("authorized"),
                            "authorization_reason":
                                (locals().get("gate") or {}).get("reason"),
                            "actual_exchange_writes": locals().get("writes", 0),
                            "confirmed":
                                (locals().get("confirm") or {}).get("confirmed"),
                            "confirmation_reason":
                                (locals().get("confirm") or {}).get("reason"),
                            "confirmed_price": str(locals().get("confirmed_px")),
                            "terminal_fill_during_amend":
                                (locals().get("confirm") or {}).get(
                                    "amend_superseded_by_terminal_fill"
                                ),
                        },
                )
            except Exception:
                pass
            return {
                **amend_out,
                "adapter": "native_partial_tp_trigger_amend",
                "chart_rollback": True,
                "revert_price": old_tr,
                "needs_reconcile": bool(amend_out.get("needs_reconcile", True)),
                "no_cr_fallback": True,
            }

        confirm = amend_out.get("confirm") or {}
        if not confirm.get("confirmed") and not confirm.get("amend_superseded_by_terminal_fill"):
            om = None
            try:
                om = sess.executor._om_or_load()
            except Exception:
                om = None
            if om is not None:
                confirm = confirm_hedge_conditional_trigger_amend(
                    om,
                    symbol=sym,
                    order_id=oid,
                    expected_trigger=rounded,
                    terminal_fill_evidence=fill_evidence,
                )
                amend_out["confirm"] = confirm

        if confirm.get("amend_superseded_by_terminal_fill"):
            from .hlm_order_exchange_lifecycle_integration_v1 import apply_worker_applied_fill_exchange_lifecycle
            from .hlm_setup_actions_v1 import HEDGE_CLOSE_25

            fill_rows = worker_fill_rows_for_symbol(sym)
            applied_pairs = [
                (str(getattr(f, "execution_id", "") or ""), str(getattr(f, "order_id", "") or ""))
                for f in fill_rows
                if str(getattr(f, "action", "") or "") == HEDGE_CLOSE_25
                and str(getattr(f, "order_id", "") or "") == oid
                and str(getattr(f, "execution_id", "") or "")
            ]
            applied_eids = [eid for eid, _ in applied_pairs]

            def _apply_terminal_fill(target: dict[str, Any]) -> None:
                apply_worker_applied_fill_exchange_lifecycle(
                    target,
                    fills=fill_rows,
                    applied_execution_ids=applied_eids,
                    applied_fill_orders=applied_pairs,
                )

            doc = mutate_real_session(sym, sess.live_setup_id, _apply_terminal_fill, root=sess.exec_root)
            sess._order_map = dict(doc.get("order_map") or {})
            try:
                from hlm.observability import ComponentId, log_decision
                log_decision(
                    ComponentId.CHART,
                    event_name='partial_tp_native_amend_outcome',
                    message='partial tp native amend outcome',
                    decision="returning",
                    inputs={
                            "symbol": sym,
                            "live_setup_id": sess.live_setup_id,
                            "live_line_ref": ref,
                            "requested_trigger": str(new_trigger),
                            "order_id": locals().get("oid"),
                        },
                    result={
                            "branch": "if: confirm.get('amend_superseded_by_terminal_fill')",
                            "preflight_ok":
                                (locals().get("pre") or {}).get("ok"),
                            "preflight_reason":
                                (locals().get("pre") or {}).get("reason"),
                            "old_trigger": str(locals().get("old_tr")),
                            "rounded_trigger": str(locals().get("rounded")),
                            "authorized":
                                (locals().get("gate") or {}).get("authorized"),
                            "authorization_reason":
                                (locals().get("gate") or {}).get("reason"),
                            "actual_exchange_writes": locals().get("writes", 0),
                            "confirmed":
                                (locals().get("confirm") or {}).get("confirmed"),
                            "confirmation_reason":
                                (locals().get("confirm") or {}).get("reason"),
                            "confirmed_price": str(locals().get("confirmed_px")),
                            "terminal_fill_during_amend":
                                (locals().get("confirm") or {}).get(
                                    "amend_superseded_by_terminal_fill"
                                ),
                        },
                )
            except Exception:
                pass
            return {
                "ok": True,
                "terminal_fill_during_amend_confirm": True,
                "actual_exchange_writes": writes,
                "adapter": "native_partial_tp_trigger_amend",
                "confirm": confirm,
                "order_id": oid,
                "historical_trigger_price": old_tr,
                "no_cr_fallback": True,
            }

        if not confirm.get("confirmed"):
            try:
                from hlm.observability import ComponentId, log_decision
                log_decision(
                    ComponentId.CHART,
                    event_name='partial_tp_native_amend_outcome',
                    message='partial tp native amend outcome',
                    decision="returning",
                    inputs={
                            "symbol": sym,
                            "live_setup_id": sess.live_setup_id,
                            "live_line_ref": ref,
                            "requested_trigger": str(new_trigger),
                            "order_id": locals().get("oid"),
                        },
                    result={
                            "branch": "if: not confirm.get('confirmed')",
                            "preflight_ok":
                                (locals().get("pre") or {}).get("ok"),
                            "preflight_reason":
                                (locals().get("pre") or {}).get("reason"),
                            "old_trigger": str(locals().get("old_tr")),
                            "rounded_trigger": str(locals().get("rounded")),
                            "authorized":
                                (locals().get("gate") or {}).get("authorized"),
                            "authorization_reason":
                                (locals().get("gate") or {}).get("reason"),
                            "actual_exchange_writes": locals().get("writes", 0),
                            "confirmed":
                                (locals().get("confirm") or {}).get("confirmed"),
                            "confirmation_reason":
                                (locals().get("confirm") or {}).get("reason"),
                            "confirmed_price": str(locals().get("confirmed_px")),
                            "terminal_fill_during_amend":
                                (locals().get("confirm") or {}).get(
                                    "amend_superseded_by_terminal_fill"
                                ),
                        },
                )
            except Exception:
                pass
            return {
                "ok": False,
                "blocked": True,
                "reason": confirm.get("reason") or "trigger_confirm_failed",
                "actual_exchange_writes": writes,
                "adapter": "native_partial_tp_trigger_amend",
                "chart_rollback": True,
                "revert_price": old_tr,
                "needs_reconcile": True,
                "no_cr_fallback": True,
                "confirm": confirm,
            }

        confirmed_px = confirm.get("trigger_price_exchange") or rounded

        def _apply_confirm(target: dict[str, Any]) -> None:
            omap = dict(target.get("order_map") or {})
            mapped_local = dict(omap.get(ref) or {})
            if str(mapped_local.get("order_id") or "") != oid:
                return
            status = str(
                mapped_local.get("exchange_status")
                or mapped_local.get("order_status")
                or ""
            ).upper()
            if status in (
                "FILLED", "CANCELLED", "CANCELED",
                "REJECTED", "DEACTIVATED",
                "PARTIALLYFILLEDCANCELED",
            ):
                return
            mapped_local["confirmed_trigger_price"] = confirmed_px
            omap[ref] = mapped_local
            target["order_map"] = omap

        doc = mutate_real_session(sym, sess.live_setup_id, _apply_confirm, root=sess.exec_root)
        line["trigger_price_exchange"] = confirmed_px
        sess._order_map = dict(doc.get("order_map") or {})
        try:
            from hlm.observability import ComponentId, log_decision
            log_decision(
                ComponentId.CHART,
                event_name='partial_tp_native_amend_outcome',
                message='partial tp native amend outcome',
                decision="returning",
                inputs={
                        "symbol": sym,
                        "live_setup_id": sess.live_setup_id,
                        "live_line_ref": ref,
                        "requested_trigger": str(new_trigger),
                        "order_id": locals().get("oid"),
                    },
                result={
                        "branch": 'function_return',
                        "preflight_ok":
                            (locals().get("pre") or {}).get("ok"),
                        "preflight_reason":
                            (locals().get("pre") or {}).get("reason"),
                        "old_trigger": str(locals().get("old_tr")),
                        "rounded_trigger": str(locals().get("rounded")),
                        "authorized":
                            (locals().get("gate") or {}).get("authorized"),
                        "authorization_reason":
                            (locals().get("gate") or {}).get("reason"),
                        "actual_exchange_writes": locals().get("writes", 0),
                        "confirmed":
                            (locals().get("confirm") or {}).get("confirmed"),
                        "confirmation_reason":
                            (locals().get("confirm") or {}).get("reason"),
                        "confirmed_price": str(locals().get("confirmed_px")),
                        "terminal_fill_during_amend":
                            (locals().get("confirm") or {}).get(
                                "amend_superseded_by_terminal_fill"
                            ),
                    },
            )
        except Exception:
            pass
        return {
            "ok": True,
            "new_trigger": confirmed_px,
            "actual_exchange_writes": writes,
            "adapter": "native_partial_tp_trigger_amend",
            "confirm": confirm,
            "order_id": oid,
        }