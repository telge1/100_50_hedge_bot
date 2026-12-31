"""P1HF-G lifecycle substates and session merge (V2 authoritative)."""

from __future__ import annotations

from typing import Any

HEDGE_PREPARED = "HEDGE_PREPARED"
HEDGE_SUBMITTING = "HEDGE_SUBMITTING"
HEDGE_PENDING_TRIGGER = "HEDGE_PENDING_TRIGGER"
HEDGE_PARTIALLY_FILLED = "HEDGE_PARTIALLY_FILLED"
HEDGE_FILLED = "HEDGE_FILLED"
HEDGE_REJECTED = "HEDGE_REJECTED"
HEDGE_UNKNOWN = "HEDGE_UNKNOWN"
HEDGE_TRIGGER_ALREADY_CROSSED = "HEDGE_TRIGGER_ALREADY_CROSSED"

TP_PREPARED = "TP_PREPARED"
TP_SUBMITTING = "TP_SUBMITTING"
TP_ACTIVE = "TP_ACTIVE"
TP_PARTIALLY_FILLED = "TP_PARTIALLY_FILLED"
TP_FILLED = "TP_FILLED"
TP_REJECTED = "TP_REJECTED"
TP_UNKNOWN = "TP_UNKNOWN"

CLOSE_REST_SUBMITTING = "CLOSE_REST_SUBMITTING"
CLOSE_REST_ACTIVE = "CLOSE_REST_ACTIVE"
CLOSE_REST_FILLED = "CLOSE_REST_FILLED"
CLOSE_REST_CANCELLED = "CLOSE_REST_CANCELLED"
CLOSE_REST_REJECTED = "CLOSE_REST_REJECTED"
CLOSE_REST_UNKNOWN = "CLOSE_REST_UNKNOWN"
CLOSE_REST_TRIGGER_ALREADY_CROSSED = "CLOSE_REST_TRIGGER_ALREADY_CROSSED"

REHEDGE_SUBMITTING = "REHEDGE_SUBMITTING"
REHEDGE_ACTIVE = "REHEDGE_ACTIVE"
REHEDGE_FILLED = "REHEDGE_FILLED"
REHEDGE_REJECTED = "REHEDGE_REJECTED"
REHEDGE_UNKNOWN = "REHEDGE_UNKNOWN"
REHEDGE_TRIGGER_ALREADY_CROSSED = "REHEDGE_TRIGGER_ALREADY_CROSSED"
REHEDGE_QTY_AMEND_SUBMITTING = "REHEDGE_QTY_AMEND_SUBMITTING"
REHEDGE_QTY_AMEND_CONFIRMED = "REHEDGE_QTY_AMEND_CONFIRMED"
REHEDGE_QTY_AMEND_UNKNOWN = "REHEDGE_QTY_AMEND_UNKNOWN"

TERMINAL_HEDGE = frozenset({HEDGE_FILLED, HEDGE_REJECTED, HEDGE_TRIGGER_ALREADY_CROSSED})
TERMINAL_TP = frozenset({TP_FILLED, TP_REJECTED})
TERMINAL_CLOSE_REST = frozenset(
    {CLOSE_REST_FILLED, CLOSE_REST_CANCELLED, CLOSE_REST_REJECTED}
)


def default_lifecycle_doc() -> dict[str, Any]:
    return {
        "schema": "p1hfg_v1",
        "hedge_state": HEDGE_PREPARED,
        "tp_state": None,
        "hedge_cum_filled_qty": "0",
        "tp_submitted_qty": None,
        "first_tp_done": False,
        "close_rest_state": None,
        "close_rest_done": False,
        "rehedge_state": None,
        "rehedge_qty_amend_state": None,
        "rehedge_cycle_gen": 0,
        "blockers": [],
        "timing": {},
    }


def merge_lifecycle(session_doc: dict[str, Any] | None) -> dict[str, Any]:
    base = default_lifecycle_doc()
    cur = (session_doc or {}).get("hedge_lifecycle_p1hfg")
    if isinstance(cur, dict):
        base.update(
            {
                k: v
                for k, v in cur.items()
                if k in base
                or k
                in (
                    "hedge_order_id",
                    "tp_order_id",
                    "tp_ack",
                    "critical",
                    "close_rest_order_id",
                    "confirmed_hedge_entry_price",
                    "confirmed_hedge_entry_order_id",
                    "confirmed_hedge_entry_price_source",
                    "confirmed_hedge_entry_trade_generation",
                    "confirmed_hedge_entry_live_setup_id",
                    "confirmed_hedge_entry_exec_qty",
                    "confirmed_hedge_entry_final",
                    "close_rest_manual_trigger",
                    "close_rest_submitted_trigger",
                    "rehedge_order_id",
                    "rehedge_submitted_qty",
                    "rehedge_submitted_trigger",
                    "rehedge_manual_trigger",
                    "rehedge_qty_amend_state",
                    "rehedge_cycle_gen",
                    "last_filled_tp_order_id",
                    "close_rest_superseded_by_partial_tp",
                    "close_rest_superseded_by_rehedge",
                    "close_rest_cancel_pending",
                    "partial_tp_clear_pending",
                    "exit_coord_blockers",
                    "opening_writes_blocked",
                )
            }
        )
    return base