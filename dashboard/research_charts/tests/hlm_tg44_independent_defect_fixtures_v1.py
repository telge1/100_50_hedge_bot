"""TG44 independent defect regression — read-only evidence + minimal synthetic seeds."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from research_charts.tests import hlm_tg44_replay_fixtures_v1 as p0

_REPO = Path(__file__).resolve().parents[3]
_P0_EVIDENCE = p0.evidence_dir()

DUP_EXEC_ID = "58e3628f-13f1-4e04-9ac5-543b2d3f4319"
PARTIAL_EXEC_ID = "e0f07eb2-0372-574b-94ae-0032293ed803"
PARTIAL_ORDER_ID = "75155d36-f259-441f-a70b-3e1ba7b41589"
AMEND_FAILED_ORDER_ID = "75155d36-f259-441f-a70b-3e1ba7b41589"


def load_json(name: str) -> Any:
    return json.loads((_P0_EVIDENCE / name).read_text(encoding="utf-8"))


def terminal_duplicate_exec_rows() -> list[dict[str, Any]]:
    from research_charts.tests import hlm_tg44_replay_fixtures_phase2_v1 as p2

    terminal = p2.load_terminal_evidence()
    return [r for r in terminal.get("executions") or [] if str(r.get("execId")) == DUP_EXEC_ID]


def ws_row_from_terminal(rest_row: dict[str, Any]) -> dict[str, Any]:
    return {
        "symbol": str(rest_row.get("symbol") or p0.SYM),
        "execId": str(rest_row.get("execId") or ""),
        "orderId": str(rest_row.get("orderId") or ""),
        "orderLinkId": str(rest_row.get("orderLinkId") or ""),
        "side": str(rest_row.get("side") or ""),
        "execQty": str(rest_row.get("execQty") or ""),
        "execPrice": str(rest_row.get("execPrice") or ""),
        "execType": str(rest_row.get("execType") or "Trade"),
        "execTime": str(rest_row.get("execTime") or ""),
    }


def partial_fill_ws_item() -> dict[str, Any]:
    msgs = p0.load_ws_replay_messages()
    return next(m for m in msgs if m["fast"]["data"][0].get("execId") == PARTIAL_EXEC_ID)


def pre_hedge_session_seed() -> dict[str, Any]:
    """Mid-lifecycle seed only — no partial TP fill booked yet."""
    return {
        "symbol": p0.SYM,
        "live_setup_id": p0.LIVE_SETUP_ID,
        "trade_generation": p0.TRADE_GENERATION,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "primary_side": "long",
        "entry_order_link_generation": 22,
        "order_map": {
            "live-entry": {
                "order_id": "ce5d4145-4bc6-4c35-bb7c-1eb7401d7f04",
                "order_link_id": "h:bb600d70:ff7b7cab:g22",
                "hedge_action": "main_long_open",
            },
            "ll-e7a1c3209566": {
                "order_id": "13b379a2-2312-4c1a-bbfd-1ec96188c3c4",
                "order_link_id": "h:bb600d70:f21f3c1e:g44",
                "hedge_action": "hedge_open_50",
            },
            "ll-a2030afcf51e": {
                "order_id": PARTIAL_ORDER_ID,
                "order_link_id": "",
                "hedge_action": "hedge_close_25",
            },
        },
        "hedge_lifecycle_p1hfg": {
            "hedge_state": "HEDGE_FILLED",
            "tp_state": "TP_ACTIVE",
            "first_tp_done": False,
        },
    }


def milestone_pre_flat_pending_intent_slice() -> dict[str, Any]:
    """Observed TG44 pre-flat session fields only (read-only checkpoint)."""
    full = load_json("milestone_session_pre_flat_20261222T111902Z.json")
    return {
        "pending_intent": copy.deepcopy(full.get("pending_intent") or {}),
        "exit_legs": copy.deepcopy(full.get("exit_legs") or {}),
    }


def flat_with_incomplete_ledger_session_seed() -> dict[str, Any]:
    """Post-flat session flags + worker ledger snapshot — does not invent exchange fills."""
    terminal = load_json("milestone_session_terminal_disk.json")
    ledger = p0.milestone_ledger_observed()
    return {
        "session_flags": {
            "entry_submit_status": terminal.get("entry_submit_status"),
            "real_session_active": terminal.get("real_session_active"),
            "accounting_recovery": terminal.get("accounting_recovery"),
        },
        "ledger_fills": copy.deepcopy(ledger.get("fills") or []),
        "ist_residual": copy.deepcopy(p0.load_ist_oracle().get("ledger_residual_at_flat_preflat") or {}),
    }


def amend_failed_event_present() -> bool:
    events = load_json("tg44_order_lifecycle_events.json")
    return any(e.get("event_type") == "order_amend_confirm_failed" for e in events)