"""Composite (execId, orderId) execution identity — TG44 terminal collision class."""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from hlm.accounting import accounting_fill_identity_key

from research_charts.hlm_execution_merge_v1 import (
    ExecutionMergeBook,
    apply_merged_to_ledger,
    historical_plain_exec_identity_ambiguous,
    raw_to_setup_fill,
)
from research_charts.hlm_worker_execution_accounting_recovery_v1 import reconcile_recovery_exec_state
from research_charts.hlm_fast_execution_v1 import classify_raw_execution, composite_execution_identity
from research_charts.hlm_recovery_v1 import PersistedExecDedupe
from research_charts.hlm_order_exchange_lifecycle_integration_v1 import apply_worker_applied_fill_exchange_lifecycle
from research_charts.hlm_setup_actions_v1 import HEDGE_CLOSE_25, HEDGE_CLOSE_REST, MAIN_LONG_OPEN
from research_charts.hlm_setup_ledger_v1 import HlmSetupFill, replay_ledger
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_DUP = "58e3628f-13f1-4e04-9ac5-543b2d3f4319"


def _terminal_collision_rows() -> list[dict]:
    evidence = (
        DASHBOARD_ROOT.parent
        / "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_TG44_TRACE_ANCHORED_REPLAY_PHASE_2_20261222/evidence/tg44_terminal_execution_exchange_evidence.json"
    )
    if not evidence.is_file():
        # Targeted §5.16 adoption: TG44 runtime evidence is not committed in
        # this lineage; synthetic rows reproduce the same collision class
        # (one shared execId across two distinct orders).
        return [
            {
                "symbol": "DOGEUSDT",
                "execId": _DUP,
                "orderId": "tg44-order-a",
                "orderLinkId": "ll-tp",
                "side": "Buy",
                "execType": "Trade",
                "execQty": "125",
                "execPrice": "0.04788",
                "execTime": "1",
            },
            {
                "symbol": "DOGEUSDT",
                "execId": _DUP,
                "orderId": "tg44-order-b",
                "orderLinkId": "ll-h",
                "side": "Sell",
                "execType": "Trade",
                "execQty": "10",
                "execPrice": "0.048",
                "execTime": "2",
            },
        ]
    terminal = json.loads(evidence.read_text(encoding="utf-8"))
    rows = [r for r in terminal.get("executions") or [] if str(r.get("execId")) == _DUP]
    if len(rows) != 2:
        pytest.skip("expected two TG44 terminal rows for duplicate execId")
    return rows


@pytest.fixture(autouse=True)
def _iso(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)


def test_tg44_duplicate_exec_id_does_not_collapse_merge_book():
    """TG44 terminal collision: shared execId across two orders yields two merge slots."""
    rows = _terminal_collision_rows()
    book = ExecutionMergeBook()
    seen: set[str] = set()
    for row in rows:
        raw = {
            **row,
            "positionIdx": 1 if row["side"] == "Buy" else 2,
            "execFee": row.get("execFee") or "0",
            "feeCurrency": "USDT",
        }
        ev = classify_raw_execution(raw, source="full", seen_exec_ids=seen)
        assert ev is not None
        book.ingest_raw_execution(ev)
    assert len(book.merges) == 2


def test_two_distinct_orders_same_exec_id_remain_separate_merge_slots():
    rows = _terminal_collision_rows()
    book = ExecutionMergeBook()
    seen: set[str] = set()
    order_ids: set[str] = set()
    for row in rows:
        raw = {
            **row,
            "positionIdx": 1 if row["side"] == "Buy" else 2,
            "execFee": row.get("execFee") or "0",
            "feeCurrency": "USDT",
        }
        ev = classify_raw_execution(raw, source="full", seen_exec_ids=seen)
        assert ev is not None and not ev.duplicate
        _st, merged = book.ingest_raw_execution(ev)
        order_ids.add(merged.order_id)
    assert len(order_ids) == 2
    assert len(book.merges) == 2


def test_repeat_same_exec_order_pair_is_duplicate():
    rows = _terminal_collision_rows()
    row = rows[0]
    raw = {
        **row,
        "positionIdx": 1 if row["side"] == "Buy" else 2,
        "execFee": "0",
        "feeCurrency": "USDT",
    }
    seen: set[str] = set()
    ev1 = classify_raw_execution(raw, source="full", seen_exec_ids=seen)
    ev2 = classify_raw_execution(raw, source="full", seen_exec_ids=seen)
    assert ev1 is not None and ev2 is not None
    assert ev2.duplicate is True


def test_fast_then_full_same_pair_single_ledger_identity():
    rows = _terminal_collision_rows()
    row = rows[0]
    base = {
        **row,
        "positionIdx": 1 if row["side"] == "Buy" else 2,
        "execFee": "0",
        "feeCurrency": "USDT",
    }
    book = ExecutionMergeBook()
    seen: set[str] = set()
    for source in ("fast", "full"):
        ev = classify_raw_execution(base, source=source, seen_exec_ids=seen)
        assert ev is not None
        book.ingest_raw_execution(ev)
    assert len(book.merges) == 1
    merged = next(iter(book.merges.values()))
    fill = raw_to_setup_fill(
        merged,
        hedge_setup_id="hlm-dogeusdt-baee881d",
        action=HEDGE_CLOSE_25,
        data_source="TEST",
    )
    assert fill is not None
    assert fill.execution_id == row["execId"]
    assert fill.order_id == row["orderId"]


def test_historical_plain_exec_id_not_rebooked_when_composite_marker_present():
    plain = "historical-plain-exec-1"
    oid = "order-aaa"
    dedupe = PersistedExecDedupe("test-setup-composite-hist")
    dedupe._seen = {plain}
    dedupe.save()
    composite = composite_execution_identity(plain, oid)
    assert dedupe.seen(plain)
    assert not dedupe.seen(composite)


def test_historical_plain_ledger_fill_blocks_ambiguous_rebook_with_order_id():
    legacy = HlmSetupFill(
        hedge_setup_id="hlm-dogeusdt-baee881d",
        symbol="DOGEUSDT",
        execution_id="legacy-plain-exec",
        order_id=None,
        order_link_id=None,
        timestamp="1",
        side="Buy",
        position_idx=1,
        action=MAIN_LONG_OPEN,
        qty=Decimal("1"),
        fill_price=Decimal("1"),
        fee=Decimal("0"),
        fee_currency="USDT",
        data_source="WORKER",
    )
    assert historical_plain_exec_identity_ambiguous(
        [legacy], exec_id="legacy-plain-exec", order_id="new-order-1"
    )
    book = ExecutionMergeBook()
    raw = {
        "symbol": "DOGEUSDT",
        "execId": "legacy-plain-exec",
        "orderId": "new-order-1",
        "orderLinkId": "",
        "side": "Buy",
        "execType": "Trade",
        "execQty": "1",
        "execPrice": "1",
        "execTime": "2",
        "positionIdx": 1,
        "execFee": "0",
        "feeCurrency": "USDT",
    }
    ev = classify_raw_execution(raw, source="full", seen_exec_ids=set())
    _st, merged = book.ingest_raw_execution(ev)
    st = replay_ledger([legacy], hedge_setup_id="hlm-dogeusdt-baee881d", symbol="DOGEUSDT", data_source="WORKER")
    seen = {accounting_fill_identity_key(legacy)}
    status = apply_merged_to_ledger(
        book,
        merged,
        state=st,
        action=MAIN_LONG_OPEN,
        seen=seen,
        primary_side="long",
        ledger_fills=[legacy],
    )
    assert status == "ignored"
    assert st.fill_count == 1


def test_reconcile_recovery_exec_state_targets_composite_merge_slot():
    rows = _terminal_collision_rows()
    row = rows[0]
    book = ExecutionMergeBook()
    ev = classify_raw_execution(
        {
            **row,
            "positionIdx": 1 if row["side"] == "Buy" else 2,
            "execFee": "0",
            "feeCurrency": "USDT",
        },
        source="full",
        seen_exec_ids=set(),
    )
    _st, merged = book.ingest_raw_execution(ev)
    merged.accounting_applied = True
    dedupe = PersistedExecDedupe("test-reconcile-composite-slot")
    dedupe.mark(composite_execution_identity(row["execId"], row["orderId"]))

    class _St:
        fills: list = []
        merge_book = book

        def dedupe_store(self):
            return dedupe

    reconcile_recovery_exec_state(_St(), row["execId"], order_id=row["orderId"])
    assert merged.accounting_applied is False
    assert not dedupe.seen(composite_execution_identity(row["execId"], row["orderId"]))


def test_shared_exec_id_lifecycle_only_advances_applied_order():
    from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED

    shared_exec = "shared-exec-lifecycle-44"
    oid_tp = "tp-order-shared-exec"
    oid_hedge = "hedge-order-shared-exec"
    sess = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-dogeusdt-baee881d-live",
        "trade_generation": 44,
        "hedge_lifecycle_p1hfg": {
            "hedge_state": HEDGE_FILLED,
            "tp_state": "TP_ACTIVE",
            "tp_order_id": oid_tp,
            "tp_ack": True,
            "tp_submitted_qty": "125",
            "first_tp_done": False,
        },
        "order_map": {
            "ll-tp": {
                "order_id": oid_tp,
                "hedge_action": "hedge_close_25",
                "partial_tp_qty": "125",
            },
            "ll-h": {"order_id": oid_hedge, "hedge_action": "hedge_open_50"},
        },
    }
    fills = [
        HlmSetupFill(
            hedge_setup_id="hlm-dogeusdt-baee881d",
            symbol="DOGEUSDT",
            execution_id=shared_exec,
            order_id=oid_tp,
            order_link_id="ll-tp",
            timestamp="1",
            side="Buy",
            position_idx=2,
            action=HEDGE_CLOSE_25,
            qty=Decimal("125"),
            fill_price=Decimal("0.04788"),
            fee=Decimal("0"),
            fee_currency="USDT",
            data_source="WORKER",
        ),
        HlmSetupFill(
            hedge_setup_id="hlm-dogeusdt-baee881d",
            symbol="DOGEUSDT",
            execution_id=shared_exec,
            order_id=oid_hedge,
            order_link_id="ll-h",
            timestamp="1",
            side="Sell",
            position_idx=2,
            action=HEDGE_CLOSE_REST,
            qty=Decimal("10"),
            fill_price=Decimal("0.048"),
            fee=Decimal("0"),
            fee_currency="USDT",
            data_source="WORKER",
        ),
    ]
    outcomes = apply_worker_applied_fill_exchange_lifecycle(
        sess,
        fills=fills,
        applied_execution_ids=[shared_exec],
        applied_fill_orders=[(shared_exec, oid_tp)],
    )
    assert len(outcomes) == 1
    assert outcomes[0].get("action") == "HEDGE_CLOSE_25"
    assert sess.get("hedge_close_25_fill_confirmed") is True


def test_raw_to_setup_fill_without_order_id_stays_fail_closed():
    from research_charts.hlm_execution_merge_v1 import MergedExecution

    merged = MergedExecution(
        exec_id="legacy-plain-only",
        symbol="DOGEUSDT",
        order_id="",
        order_link_id="",
        qty=Decimal("1"),
        price=Decimal("1"),
        side="Buy",
        position_idx=2,
        full_seen=True,
    )
    assert (
        raw_to_setup_fill(
            merged,
            hedge_setup_id="hlm-dogeusdt-baee881d",
            action=HEDGE_CLOSE_25,
            data_source="TEST",
        )
        is None
    )