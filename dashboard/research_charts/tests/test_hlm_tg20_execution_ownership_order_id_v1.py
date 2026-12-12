"""Regression: REAL tg20 partial TP fill with empty orderLinkId (orderId-bound)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from research_charts.hlm_execution_merge_v1 import ExecutionMergeBook, apply_merged_to_ledger
from research_charts.hlm_fast_execution_v1 import classify_raw_execution
from research_charts.hlm_setup_actions_v1 import HEDGE_CLOSE_25, HEDGE_OPEN_50, MAIN_LONG_OPEN
from research_charts.hlm_setup_ledger_v1 import replay_ledger
from research_charts.hlm_worker_ownership_v1 import classify_event_ownership

_SETUP = "hlm-dogeusdt-baee881d"
_LIVE = f"{_SETUP}-live"
_SYM = "DOGEUSDT"


def _tg20_session() -> dict:
    prod = Path(
        "/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/research_charts/user_data"
        "/hlm_live_real_exec_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json"
    )
    if prod.is_file():
        return json.loads(prod.read_text(encoding="utf-8"))
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": 20,
        "order_map": {
            "live-entry": {
                "order_id": "cde9365b-0280-4e9f-ad66-1132dd5c6c58",
                "order_link_id": "h:bb600d70:13527ac5:g53",
            },
            "ll-22765e4135a5": {
                "order_id": "8b935c01-7b0f-4b95-9262-50711a4c3cb4",
                "order_link_id": None,
                "hedge_action": "hedge_close_25",
                "partial_tp_qty": "125",
            },
        },
    }


def test_tg20_partial_tp_empty_link_accepted_by_order_id():
    sess = _tg20_session()
    owner = classify_event_ownership(
        order_link_id="",
        order_id="8b935c01-7b0f-4b95-9262-50711a4c3cb4",
        symbol=_SYM,
        active_setups={_SYM: _SETUP},
        session_doc=sess,
        position_idx=2,
        side="Buy",
    )
    assert owner["ownership"] == "accepted"
    assert owner["action"] == HEDGE_CLOSE_25
    assert owner.get("resolution") == "order_id"


def test_unknown_order_id_with_empty_link_still_quarantined():
    sess = _tg20_session()
    owner = classify_event_ownership(
        order_link_id="",
        order_id="00000000-0000-0000-0000-000000000099",
        symbol=_SYM,
        active_setups={_SYM: _SETUP},
        session_doc=sess,
    )
    assert owner["ownership"] == "quarantine"
    assert owner["reason"] == "unknown_order_id"


def test_contradictory_link_and_order_id_rejected():
    sess = _tg20_session()
    entry_link = sess["order_map"]["live-entry"]["order_link_id"]
    owner = classify_event_ownership(
        order_link_id=entry_link,
        order_id="8b935c01-7b0f-4b95-9262-50711a4c3cb4",
        symbol=_SYM,
        active_setups={_SYM: _SETUP},
        session_doc=sess,
        position_idx=1,
        side="Buy",
    )
    assert owner["ownership"] == "quarantine"
    assert owner["reason"] == "contradictory_order_identity"


def test_duplicate_ws_apply_once_for_tg20_partial_tp():
    sess = _tg20_session()
    book = ExecutionMergeBook()
    ingest_seen: set[str] = set()
    ledger_seen: set[str] = set()
    raw_row = {
        "execId": "7da3d3dd-8f3f-5203-adce-57cba1050ebc",
        "orderId": "8b935c01-7b0f-4b95-9262-50711a4c3cb4",
        "orderLinkId": "",
        "symbol": _SYM,
        "side": "Buy",
        "execQty": "125",
        "execPrice": "0.04767",
        "execFee": "0.00327732",
        "feeCurrency": "USDT",
        "execTime": "1797069327112",
        "isMaker": False,
        "execType": "Trade",
        "positionIdx": 2,
        "closedSize": "125",
    }
    ev = classify_raw_execution(raw_row, source="full", seen_exec_ids=ingest_seen)
    assert ev is not None and not ev.ignored_reason
    status1, merged1 = book.ingest_raw_execution(ev)
    owner = classify_event_ownership(
        order_link_id=merged1.order_link_id,
        order_id=merged1.order_id,
        symbol=_SYM,
        active_setups={_SYM: _SETUP},
        session_doc=sess,
        position_idx=merged1.position_idx,
        side=merged1.side,
    )
    assert owner["ownership"] == "accepted"
  # seed ledger with tg20 entry + hedge
    state = replay_ledger([], hedge_setup_id=_SETUP, symbol=_SYM, data_source="WORKER")
    for row in (
        {
            "execution_id": "cbeb11af-8ae5-55b0-a275-71088ab81f93",
            "order_id": "cde9365b-0280-4e9f-ad66-1132dd5c6c58",
            "action": MAIN_LONG_OPEN,
            "side": "Buy",
            "position_idx": 1,
            "qty": Decimal("500"),
            "fill_price": Decimal("0.04768"),
            "fee": Decimal("0"),
        },
        {
            "execution_id": "5a4261c4-8f3f-5203-adce-57cba1050ebc",
            "order_id": "c2d068f5-8665-4c80-b0ff-882c93f088d0",
            "action": HEDGE_OPEN_50,
            "side": "Sell",
            "position_idx": 2,
            "qty": Decimal("250"),
            "fill_price": Decimal("0.04768"),
            "fee": Decimal("0"),
        },
    ):
        from research_charts.hlm_setup_ledger_v1 import HlmSetupFill, apply_fill

        apply_fill(
            state,
            HlmSetupFill(
                hedge_setup_id=_SETUP,
                symbol=_SYM,
                execution_id=row["execution_id"],
                order_id=row["order_id"],
                order_link_id=None,
                timestamp="2026-12-12T09:29:40Z",
                side=row["side"],
                position_idx=row["position_idx"],
                action=row["action"],
                qty=row["qty"],
                fill_price=row["fill_price"],
                fee=row["fee"],
                fee_currency="USDT",
                data_source="WORKER",
            ),
            seen=ledger_seen,
        )
    apply_merged_to_ledger(
        book,
        merged1,
        state=state,
        action=owner["action"],
        seen=ledger_seen,
        primary_side="long",
    )
    assert state.long_qty == Decimal("500")
    assert state.short_qty == Decimal("125")
    _, merged2 = book.ingest_raw_execution(ev)
    dup = apply_merged_to_ledger(
        book,
        merged2,
        state=state,
        action=owner["action"],
        seen=ledger_seen,
        primary_side="long",
    )
    assert dup == "duplicate"
    assert state.short_qty == Decimal("125")


if __name__ == "__main__":
    pytest.main([__file__, "-q"])